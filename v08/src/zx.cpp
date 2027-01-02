#include "zx.h"
#include <QFile>
#include <QFileInfo>
#include <QRegularExpression>
#include <QtMath>
#include <algorithm>
#include <array>
#include <cmath>

Bytes resource(const QString &name)
{
    QFile f(":/" + name);
    if (!f.open(QIODevice::ReadOnly))
        qFatal("No resource called %s", qPrintable(name));
    return f.readAll();
}

Attrs blank_attrs() { static const Attrs a(SIZE, FLASH); return a; }
const Text &no_text() { static const Text t(SIZE, std::string()); return t; }

bool any_text(const Text &text)
{
    return std::any_of(text.begin(), text.end(), [](const std::string &s) { return !s.empty(); });
}

// ---------------------------------------------------------------- colours

quint32 rgb(int index)
{
    const int v = index & 8 ? 255 : 215;
    return 0xff000000u | (index & 2 ? v : 0) << 16 | (index & 4 ? v : 0) << 8 | (index & 1 ? v : 0);
}

int layer_colour(int attr, Layer layer)
{
    return (layer == INK ? attr & 7 : attr >> 3 & 7) | (attr & BRIGHT ? 8 : 0);
}

int set_layer(int attr, Layer layer, int colour, int bright)
{
    attr = layer == INK ? (attr & ~7) | colour : (attr & ~0x38) | colour << 3;
    if (bright >= 0)
        attr = bright ? attr | BRIGHT : attr & ~BRIGHT;
    if (!(attr & 0x3F))                          // black on black: BRIGHT is meaningless
        attr &= ~BRIGHT;
    return attr | FLASH;
}

// ---------------------------------------------------------------- text

const QStringList &keywords()
{
    static const QStringList words = [] {
        QStringList w = QString(
            "RND INKEY$ PI FN POINT SCREEN$ ATTR AT TAB VAL$ CODE VAL LEN SIN COS TAN ASN ACS ATN LN "
            "EXP INT SQR SGN ABS PEEK IN USR STR$ CHR$ NOT BIN OR AND <= >= <> LINE THEN TO STEP "
            "DEF_FN CAT FORMAT MOVE ERASE OPEN_# CLOSE_# MERGE VERIFY BEEP CIRCLE INK PAPER FLASH BRIGHT "
            "INVERSE OVER OUT LPRINT LLIST STOP READ DATA RESTORE NEW BORDER CONTINUE DIM REM FOR "
            "GO_TO GO_SUB INPUT LOAD LIST LET PAUSE NEXT POKE PRINT PLOT RUN SAVE RANDOMIZE IF CLS "
            "DRAW CLEAR RETURN COPY").split(' ');
        for (QString &s : w)
            s.replace('_', ' ');
        return w;
    }();
    return words;
}

static bool letter(int c) { return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z'); }

// What a square holds after printing a code in it with OVER 1. The same again takes it away, and
// two block graphics make another. The order never shows, so it is always the same one: letters,
// then the rest.
std::string printed_over(const std::string &square, int code)
{
    std::string codes;
    for (char c : square)
        if (c != ' ')
            codes += c;
    const size_t there = codes.find(char(code));
    if (there != std::string::npos) {
        codes.erase(there, 1);
    } else if (code >= 128) {
        int blocks = code & 15;
        std::string kept;
        for (char c : codes)
            if (quint8(c) >= 128)
                blocks ^= c & 15;
            else
                kept += c;
        codes = kept;
        if (blocks)
            codes += char(128 + blocks);
    } else if (code > 32) {
        codes += char(code);
    }
    std::sort(codes.begin(), codes.end(), [](char a, char b) {
        auto key = [](quint8 c) { return std::make_tuple(c >= 128, !letter(c), c); };
        return key(quint8(a)) < key(quint8(b));
    });
    return codes;
}

// The pixels of everything in a square. 32-127 are the Spectrum's own, (C) Amstrad, now part of Sky.
std::array<quint8, 8> glyph(const std::string &square)
{
    static const Bytes font = resource("font.bin");
    std::array<quint8, 8> out{};
    for (char ch : square) {
        const int c = quint8(ch);
        for (int y = 0; y < 8; ++y) {
            if (c >= 128) {                      // bits 0-3: top right, top left, then the bottom
                const int two = c >> (y < 4 ? 0 : 2);
                out[y] ^= (two & 1 ? 15 : 0) | (two & 2 ? 240 : 0);
            } else if (c == SPACE_MARK) {
                out[y] ^= y == 3 || y == 4 ? 0x18 : 0;
            } else if (c >= 32) {
                out[y] ^= u8(font, c * 8 - 256 + y);
            }
        }
    }
    return out;
}

// What the ROM prints for a keyword. spaced: the last thing printed was a space.
std::string spoken(int token, bool spaced)
{
    const std::string word = keywords().at(token - 165).toStdString();
    std::string out = token >= 197 && letter(word[0]) && !spaced ? " " : "";
    out += word;
    if (token >= 168 && (letter(word.back()) || word.back() == '$'))
        out += ' ';
    return out;
}

namespace {

struct Keyword { int token; std::string codes; bool ends; };     // codes has 0 for a space
const std::vector<Keyword> &keyword_table(bool spaced)
{
    static const auto tables = [] {
        std::array<std::vector<Keyword>, 2> t;
        for (int s = 0; s < 2; ++s)
            for (int token = 165; token < 165 + keywords().size(); ++token) {
                std::string words = spoken(token, s);
                const bool ends = words.back() == ' ';
                std::replace(words.begin(), words.end(), ' ', '\0');
                t[s].push_back({token, words, ends});
            }
        return t;
    }();
    return tables[spaced];
}

struct Way { int at; bool spaced, over; std::string way; int tabs; };

bool shorter(const Way &a, const Way &b)
{
    return std::pair(a.way.size(), a.tabs) < std::pair(b.way.size(), b.tabs);
}
struct Pass { std::string text; QMap<int, std::string> extras; };
constexpr int LOWEST = (ROWS - 1) * COLS - 1;    // the last square that AT can reach

// Every short way to PRINT some text. Works along the screen, keeping the shortest way to reach
// each position in each state: whether the last thing printed was a space (the ROM then leaves
// out the space before a keyword), and whether it is still at the end of the row above. If two are
// the same length, the one with fewer TABs is better, so AT wins a tie. starts is a list of ways
// to begin. extras holds the codes to go back and print over a square, straight
// after it.
std::vector<Way> along(const Pass &pass, const std::vector<Way> &starts)
{
    const std::string &text = pass.text;
    int last = SIZE - 1;
    while (!text[last])
        --last;
    std::vector<int> following(SIZE);            // the next square with something in it
    for (int i = SIZE - 1, n = SIZE; i >= 0; --i)
        following[i] = n = text[i] ? i : n;
    std::vector<std::vector<Way>> ways(SIZE + 1);
    auto reach = [&](int at, bool spaced, bool over, const std::string &way, int tabs) {
        if (at < 0 || at > SIZE)
            return;
        for (Way &w : ways[at])
            if (w.spaced == spaced && w.over == over) {
                const Way now{at, spaced, over, way, tabs};
                if (shorter(now, w))
                    w = now;
                return;
            }
        ways[at].push_back({at, spaced, over, way, tabs});
    };
    for (const Way &w : starts)
        reach(w.at, w.spaced, w.over, w.way, w.tabs);
    for (int at = 0; at <= last; ++at) {
        const int code = quint8(text[at]), n = following[at], column = at % COLS;
        for (size_t k = 0; k < ways[at].size(); ++k) {
            const Way here = ways[at][k];
            auto step = [&](int to, std::initializer_list<int> extra, int spaced = -1, int over = -1,
                            int tab = 0) {
                std::string way = here.way;
                for (int b : extra)
                    way += char(b);
                reach(to, spaced < 0 ? here.spaced : spaced, over < 0 ? to % COLS == 0 : over, way,
                      here.tabs + tab);
            };
            if (pass.extras.contains(at)) {
                std::string way = here.way + char(code);
                bool blocks = code >= 128;
                for (char c : pass.extras[at]) {
                    way += char(8);
                    way += c;
                    blocks &= quint8(c) >= 128;
                }
                reach(at + 1, here.spaced && blocks, (at + 1) % COLS == 0, way, here.tabs);
                continue;
            }
            if (!code || code >= 128)
                step(at + 1, {code ? code : 128});           // 128 is a block with no dots
            if (code < 128)
                step(at + 1, {code ? code : 32}, !code);
            for (const Keyword &w : keyword_table(here.spaced)) {
                if (w.codes[0] != text[at])
                    continue;
                const int size = int(w.codes.size()), end = at + size;
                auto inside = pass.extras.lowerBound(at);
                if (inside != pass.extras.end() && inside.key() < end)
                    continue;
                if (text.compare(at, size, w.codes) == 0)
                    step(end, {w.token}, w.ends);
                else if (w.ends && end % COLS && end <= SIZE && text[end - 1]
                         && text.compare(at, size - 1, w.codes, 0, size - 1) == 0)
                    step(end - 1, {w.token, 8}, 1, 0);       // back over the space
            }
            if (code)
                continue;
            const int row_end = at - column + COLS;
            if (!here.over && row_end <= n)
                step(row_end, {13}, -1, 0);                  // ENTER
            const int comma = column < 16 ? at - column + 16 : row_end;
            if (comma <= n)
                step(comma, {6}, 1);
            for (int to : {n - 1, n, std::min(n, LOWEST)})
                if (to > at) {
                    if (to - at < COLS)
                        step(to, {23, to % COLS, 0}, 1, -1, 1);      // TAB
                    if (to <= LOWEST)
                        step(to, {22, to / COLS, to % COLS}, -1, 0);         // AT
                }
        }
    }
    std::vector<Way> out;
    for (int at = last + 1; at <= SIZE; ++at)
        out.insert(out.end(), ways[at].begin(), ways[at].end());
    return out;
}

// PRINT one lot of text after another. All but the first go over what is there. The first
// replaces it, so a tape can print the whole string again.
std::string print_passes(const std::vector<Pass> &passes)
{
    std::vector<Way> ways{{0, true, false, "", 0}};
    for (size_t n = 0; n < passes.size(); ++n) {
        if (n == 1)
            for (Way &w : ways)
                w.way += "\x15\x01";             // OVER 1
        if (n) {
            int first = 0;
            while (!passes[n].text[first])
                ++first;
            std::vector<Way> starts;
            for (const Way &w : ways) {
                if (w.at <= first)
                    starts.push_back(w);
                else if (w.at - first <= 3 && (w.at - 1) / COLS == first / COLS)
                    starts.push_back({first, w.spaced, false, w.way + std::string(w.at - first, char(8)),
                                      w.tabs});
                for (int to : {first - 1, first}) {
                    to = std::min(to, LOWEST);
                    if (to >= 0)
                        starts.push_back({to, w.spaced, false,
                                          w.way + char(22) + char(to / COLS) + char(to % COLS), w.tabs});
                }
            }
            ways = starts;
        }
        ways = along(passes[n], ways);
    }
    return std::min_element(ways.begin(), ways.end(), shorter)->way;
}

// Where squares hold more than one character, put any that spell a keyword at the front.
void keyword_first(std::vector<std::string> &stacks)
{
    std::vector<bool> done(SIZE);
    std::vector<int> deep;
    for (int i = 0; i < SIZE; ++i)
        if (stacks[i].size() > 1)
            deep.push_back(i);
    for (int at : deep) {
        std::tuple<int, int, std::string> best{0, 0, ""};
        for (const Keyword &w : keyword_table(true)) {
            std::string codes = w.codes;
            while (!codes.empty() && !codes.back())
                codes.pop_back();
            const int size = int(codes.size());
            for (int start = std::max(0, at - size + 1); start <= at; ++start) {
                bool fits = start + size <= SIZE;
                for (int k = 0; fits && k < size; ++k)
                    fits = !done[start + k] && (codes[k] ? stacks[start + k].find(codes[k]) != std::string::npos
                                                         : stacks[start + k].empty());
                if (fits)
                    best = std::max(best, std::make_tuple(size, start, codes));
            }
        }
        const auto &[size, start, codes] = best;
        for (int k = 0; k < size; ++k) {
            done[start + k] = true;
            std::string &there = stacks[start + k];
            if (codes[k]) {
                there.erase(there.find(codes[k]), 1);
                there.insert(there.begin(), codes[k]);
            }
        }
    }
}

// A string that PRINTs this text, starting from the top left. It is the shortest there is, unless
// there are characters over others. Those come after everything else. If there are two or more to
// go over a square, each run of them is either printed in one go, moving back each time, or takes
// another trip down the screen. This looks for the best mixture, but doesn't try them all.
std::string packed(const Text &text)
{
    std::vector<std::string> stacks(SIZE);
    auto any = [&] { return std::any_of(stacks.begin(), stacks.end(), [](auto &s) { return !s.empty(); }); };
    for (int i = 0; i < SIZE; ++i)
        if (text[i] != " ")
            stacks[i] = text[i];
    if (!any())
        return "";
    keyword_first(stacks);
    Pass first{std::string(SIZE, '\0'), {}};
    for (int i = 0; i < SIZE; ++i)
        if (!stacks[i].empty()) {
            first.text[i] = stacks[i][0];
            stacks[i].erase(0, 1);
        }
    if (!any())
        return print_passes({first});
    keyword_first(stacks);
    std::vector<std::vector<int>> runs;
    size_t depths = 0;
    for (int i = 0; i < SIZE; ++i) {
        depths = std::max(depths, stacks[i].size());
        if (stacks[i].size() > 1) {
            if (!runs.empty() && runs.back().back() == i - 1)
                runs.back().push_back(i);
            else
                runs.push_back({i});
        }
    }
    auto attempt = [&](const std::vector<bool> &now) {       // now: whether to print each run in one go
        Pass second{std::string(SIZE, '\0'), {}};
        for (int i = 0; i < SIZE; ++i)
            if (!stacks[i].empty())
                second.text[i] = stacks[i][0];
        for (size_t r = 0; r < runs.size(); ++r)
            if (now[r])
                for (int i : runs[r])
                    second.extras[i] = stacks[i].substr(1);
        std::vector<Pass> passes{first, second};
        for (size_t depth = 1; depth < depths; ++depth) {
            Pass layer{std::string(SIZE, '\0'), {}};
            bool some = false;
            for (size_t r = 0; r < runs.size(); ++r)
                if (!now[r])
                    for (int i : runs[r])
                        if (depth < stacks[i].size()) {
                            layer.text[i] = stacks[i][depth];
                            some = true;
                        }
            if (some)
                passes.push_back(layer);
        }
        return print_passes(passes);
    };
    std::vector<bool> best;
    for (const auto &run : runs)
        best.push_back(run.size() < 4);
    std::string string = attempt(best);
    auto consider = [&](const std::vector<bool> &now) {
        const std::string found = attempt(now);
        if (found.size() < string.size()) {
            best = now;
            string = found;
        }
    };
    if (!runs.empty()) {
        consider(std::vector<bool>(runs.size(), true));
        consider(std::vector<bool>(runs.size(), false));
        for (size_t n = 0; runs.size() <= 8 && n < runs.size(); ++n) {
            std::vector<bool> now = best;
            now[n] = !now[n];
            consider(now);
        }
    }
    return string;
}

// The last few answers, as the same question is asked again and again
template <typename Value> struct Recent {
    QList<QPair<Text, Value>> kept;
    template <typename Make> Value get(const Text &text, Make make)
    {
        for (qsizetype i = 0; i < kept.size(); ++i)
            if (kept[i].first.constData() == text.constData() || kept[i].first == text) {
                kept.move(i, 0);
                return kept.first().second;
            }
        kept.prepend({text, make(text)});
        if (kept.size() > 24)
            kept.removeLast();
        return kept.first().second;
    }
};

} // namespace

Bytes pack(const Text &text)
{
    static Recent<Bytes> recent;
    return recent.get(text, [](const Text &t) { return Bytes::fromStdString(packed(t)); });
}

// The text that a PRINT string makes, or nothing if it holds something we never use. makers, if
// there is one, gets a list for each square: where in the string the bytes that print there are.
std::optional<Text> unpack(const Bytes &data, QList<QList<int>> *makers)
{
    Text text = no_text();
    int at = 0, i = 0, start = 0;
    bool over = false, spaced = true, both = false, bad = false;
    if (makers)
        *makers = QList<QList<int>>(SIZE);
    auto made = [&](bool printed = true) {
        if (!makers)
            return;
        if (!both)
            (*makers)[at].clear();
        if (printed)
            (*makers)[at] << start;
    };
    auto next = [&] {
        if (i < data.size())
            return u8(data, i++);
        bad = true;
        return 0;
    };
    auto put = [&](const std::string &words, bool keep_space = true) {
        for (char c : words) {
            if (at >= SIZE) {
                bad = true;
                return;
            }
            if (c != ' ') {
                text[at] = printed_over(both ? text[at] : "", quint8(c));
                made();
            } else if (!both || text[at].empty()) {
                text[at] = keep_space ? " " : "";
                made(u8(data, start) != 6 && u8(data, start) != 23);     // the comma and TAB skip squares
            }
            ++at;
            spaced = c == ' ';
            over = at % COLS == 0;
        }
    };
    while (i < data.size() && !bad) {
        start = i;
        const int b = next(), column = at % COLS;
        if (b >= 32 && b < 128) {
            put(std::string(1, char(b)), false);
        } else if (b >= 128 && b < 144) {
            if (at >= SIZE)
                return {};
            text[at] = printed_over(both ? text[at] : "", b);
            made();
            over = ++at % COLS == 0;
        } else if (b >= 165) {
            put(spoken(b, spaced));
        } else if (b == 6) {
            put(std::string(16 - column % 16, ' '), false);
        } else if (b == 8 && at) {
            --at;
            over = false;
        } else if (b == 13) {
            at = over ? at : at - column + COLS;
            over = false;
        } else if (b == 20) {                    // INVERSE, from 0.6: read past it
            next();
        } else if (b == 21) {
            const int on = next();
            if (on > 1)
                return {};
            both = on;
        } else if (b == 22) {
            const int row = next(), to = next();
            if (row >= ROWS - 1 || to >= COLS)
                return {};
            at = row * COLS + to;
            over = false;
        } else if (b == 23) {
            put(std::string(((next() - column) % COLS + COLS) % COLS, ' '), false);
            next();
            spaced = true;
        } else {
            return {};
        }
    }
    if (bad)
        return {};
    return text;
}

// The same text, with a space in each square where a keyword in its PRINT string will print one,
// and in no others.
Text respaced(const Text &text)
{
    static Recent<Text> recent;
    return recent.get(text, [](const Text &t) { return *unpack(pack(t)); });
}

// What the ROM prints, in parts. Control codes are in braces, and there is a dot for each space
// that comes with a keyword.
QList<Spelled> spelled(const Bytes &data)
{
    static const QString quarters = QString::fromUtf8(" ▝▘▀▗▐▚▜▖▞▌▛▄▟▙█");
    static const QStringList controls{"INK", "PAPER", "FLASH", "BRIGHT", "INVERSE", "OVER", "AT", "TAB"};
    QList<Spelled> parts;
    bool spaced = true;
    for (int at = 0; at < data.size();) {
        const int b = u8(data, at), start = at++;
        QString words;
        if (b >= 165) {
            const QString word = QString::fromStdString(spoken(b, spaced));
            spaced = word.endsWith(' ');
            words = QString(word.startsWith(' '), QChar(0xb7)) + word.trimmed() + QString(spaced, QChar(0xb7));
        } else if (b >= 32) {
            spaced = b == 32;
            words = b >= 144 ? QString("{UDG %1}").arg(QChar(b - 79)) : b >= 128 ? QString(quarters[b - 128])
                  : b == 94 ? QString(QChar(0x2191)) : b == 96 ? QString(QChar(0xa3))
                  : b == 127 ? QString(QChar(0xa9)) : QString(QChar(b));
        } else if (b >= 16 && b < 24) {
            QStringList args;
            bool nothing = false;
            for (int n = b >= 22 ? 2 : 1; n && at < data.size(); --n) {
                nothing = args.size() == 1 && !u8(data, at);
                args << QString::number(u8(data, at++));
            }
            if (b == 23 && nothing)              // TAB's second byte never matters
                args.removeLast();
            words = QString("{%1 %2}").arg(controls[b - 16], args.join(','));
        } else {
            words = b == 6 ? "{,}" : b == 8 ? "{<}" : b == 9 ? "{>}" : b == 13 ? "{ENTER}"
                                                                     : QString("{%1}").arg(b);
        }
        parts << Spelled{words, start, at};
    }
    return parts;
}

// Which parts of spelled(packed) print on which squares. Control codes go with the character
// after them.
QList<Printing> printing(const Bytes &packed)
{
    QList<QList<int>> makers;
    unpack(packed, &makers);
    QMap<int, Cells> squares;
    for (int i = 0; i < SIZE; ++i)
        for (int start : makers[i])
            squares[start] << QPoint(i % COLS, i / COLS);
    const QList<Spelled> parts = spelled(packed);
    QList<Printing> groups;
    int first = 0;
    for (int n = 1; n <= parts.size(); ++n)
        if (const int start = parts[n - 1].start; u8(packed, start) >= 32 || n == parts.size()) {
            groups << Printing{first, n, squares.value(start)};
            first = n;
        }
    return groups;
}

// ---------------------------------------------------------------- the steg: hidden in FLASH

// Where a square's ink and paper are the same, nobody can see whether FLASH is on, so it is a
// spare bit. FLASH off is a 1. In order: the flag, a 1 then a 0, to say that there is something
// here; three bits of border; eight for the length of the text; then the text as a PRINT string.
// After that, if there is room, four bits for the length of the picture's name, seven for each
// letter of it, and thirteen for the version that saved it. A picture with FLASH on everywhere has
// no flag, and nor does one with none. The idea is BlueChip's, flag and all.

Attrs shown(const Bytes &data)
{
    Attrs out;
    out.reserve(data.size());
    for (char b : data)
        out << quint8(quint8(b) | FLASH);
    return out;
}

Attrs shown(const Attrs &data)
{
    Attrs out = data;
    for (quint8 &b : out)
        b |= FLASH;
    return out;
}

Bytes as_bytes(const Attrs &attrs) { return Bytes(reinterpret_cast<const char *>(attrs.constData()), attrs.size()); }

static bool solid(int a) { return (a & 7) == (a >> 3 & 7); }

QList<int> solid_squares(const Attrs &attrs)
{
    QList<int> out;
    for (int i = 0; i < attrs.size(); ++i)
        if (solid(attrs[i]))
            out << i;
    return out;
}

static int floor_div(int a, int b) { return a >= 0 ? a / b : -((-a + b - 1) / b); }

int room(const Attrs &attrs)
{
    return std::min(std::max(0, floor_div(int(solid_squares(attrs).size()) - SPARE, 8) - 1), 255);
}

// used/available+spare: bytes of text, then squares left over. Less than nothing spare is how many
// more squares it needs.
QString counter(int used, const Attrs &attrs)
{
    const int left = int(solid_squares(attrs).size()) - SPARE;
    return QString::asprintf("%d/%d%+d", used, room(attrs), left < 0 ? left : left % 8);
}

// As much of the text as there is room for, losing characters from the end.
Text trimmed(const Attrs &attrs, const Text &text)
{
    const int space = room(attrs);
    auto part = [&](int size) { return text.first(size) + no_text().sliced(size); };
    if (pack(text).size() <= space)
        return text;
    int low = 0, high = SIZE;
    while (low < high) {                         // the longest part that fits
        const int middle = (low + high + 1) / 2;
        if (pack(part(middle)).size() <= space)
            low = middle;
        else
            high = middle - 1;
    }
    while (pack(part(low)).size() > space)
        --low;
    return part(low);
}

// What can be used of a name: 15 letters at most, that a file could have in its name.
QString clean_name(const QString &name)
{
    QString out;
    for (QChar c : name)
        if (c >= QChar(' ') && c < QChar(0x7f) && !QString("\\/:*?\"<>|").contains(c))
            out += c;
    return out.left(NAME_LIMIT).trimmed();
}

// Is there room for the name, and for the version? used is the bytes of text. If the name doesn't
// fit then its length is 0, and the version can still go in.
std::pair<bool, bool> signs(const Attrs &attrs, int used, const QString &name)
{
    const int left = int(solid_squares(attrs).size()) - SPARE - 8 - 8 * used;
    const int takes = 4 + 7 * int(name.size());
    const bool named = left >= takes;
    return {named, left >= (named ? takes : 4) + 13};
}

// How many squares are plotted, which is to say not solid, and two limits: the most there can be
// without losing whatever still fits after the text, and the most if neither the name nor the
// version matters.
Plots plots(const Attrs &attrs, int used, const QString &name)
{
    const auto [named, signed_] = signs(attrs, used, name);
    const int tail = signed_ || (named && !name.isEmpty()) ? 4 + 7 * int(name.size()) * named + 13 * signed_ : 0;
    const int spare = SIZE - SPARE - 8 - 8 * used;
    const int most = std::max(0, used ? spare : SIZE - SPARE);           // with no text, the length can go too
    return {SIZE - int(solid_squares(attrs).size()), tail ? std::max(0, spare - tail) : most, most};
}

QString badge(const QString &version) { return version.isEmpty() ? "" : "v" + QString(version).remove('.'); }

static std::vector<int> hidden_bits(const Attrs &data)
{
    std::vector<int> bits;
    for (int i : solid_squares(data))
        bits.push_back(!(data[i] & FLASH));
    return bits;
}

static Attrs raw(const Bytes &data)
{
    Attrs out;
    for (char b : data)
        out << quint8(b);
    return out;
}

// The name and version after the text in a picture with the flag, or "" for either.
static std::pair<QString, QString> signature(const Bytes &data)
{
    const std::vector<int> bits = hidden_bits(raw(data));
    size_t from = SPARE;
    if (bits.size() < 2 || bits[0] != 1 || bits[1] != 0)
        return {};
    auto take = [&](size_t count) {
        int value = 0;
        if (from <= bits.size() && bits.size() - from >= count)
            for (size_t i = 0; i < count; ++i)
                value = value * 2 + bits[from + i];
        from = std::min(from + count, std::max(from, bits.size()));
        return value;
    };
    const int text = take(8);
    from = std::min(from + 8 * text, std::max(from, bits.size()));
    const int length = take(4);
    if (from > bits.size() || int(bits.size() - from) < 7 * length)
        return {};
    QString name;
    for (int i = 0; i < length; ++i)
        name += QChar(take(7));
    const int a = take(2), b = take(4), c = take(7);
    const QString version = a + b + c && b < 10 && c < 100 ? QString::asprintf("%d.%d.%02d", a, b, c) : "";
    return {name == clean_name(name) ? name : "", version};
}

void need_solid(const Attrs &attrs, int wanted)
{
    const int have = int(solid_squares(attrs).size());
    if (have < wanted)
        throw NoRoom(QString("This picture needs %1 more solid squares, with ink and paper the same colour. It "
                             "has %2, and %3 are needed to hide the border colour in.")
                         .arg(wanted - have).arg(have).arg(wanted));
}

// A picture with its border and text hidden in it, and its name and version if they fit.
Bytes hide(const Picture &p)
{
    Attrs out = shown(p.attrs);
    const Bytes text = pack(p.text);
    const int have = room(p.attrs);
    if (text.size() > have) {
        const int over = int(text.size()) - have;
        throw NoRoom(QString("The text doesn't fit. It takes %1 bytes and this picture has room for %2. Cut %3 "
                             "byte%4, or make more squares solid: ink and paper the same colour.")
                         .arg(text.size()).arg(have).arg(over).arg(over > 1 ? "s" : ""));
    }
    need_solid(p.attrs, SPARE);
    std::vector<int> bits{1, 0};
    auto add = [&](int value, int size) {
        for (int n = size - 1; n >= 0; --n)
            bits.push_back(value >> n & 1);
    };
    add(p.border, 3);
    const auto [named, signed_] = signs(p.attrs, int(text.size()), p.name);
    const QString name = named ? p.name : "", version = signed_ ? p.version : "";
    if (!text.isEmpty() || !name.isEmpty() || !version.isEmpty()) {
        add(int(text.size()), 8);
        for (char b : text)
            add(quint8(b), 8);
        add(int(name.size()), 4);
        for (QChar c : name)
            add(c.unicode(), 7);
        const QStringList parts = version.split('.');
        if (parts.size() == 3) {
            add(parts[0].toInt(), 2);
            add(parts[1].toInt(), 4);
            add(parts[2].toInt(), 7);
        }
    }
    const QList<int> squares = solid_squares(p.attrs);
    for (size_t i = 0; i < bits.size() && i < size_t(squares.size()); ++i)
        if (bits[i])
            out[squares[i]] &= ~FLASH;
    return as_bytes(out);
}

// As hide, but the way 0.5 did it: the border in the first three solid squares, with no flag and
// no text.
static Bytes hide_border(const Attrs &attrs, int border)
{
    need_solid(attrs, OLD_SPARE);
    Attrs out = shown(attrs);
    const QList<int> squares = solid_squares(attrs);
    for (int n = 0; n < 3; ++n)
        if (border & 4 >> n)
            out[squares[n]] &= ~FLASH;
    return as_bytes(out);
}

// The border and text hidden in a picture. Pictures from 0.5.13 to 0.6.01 had no flag. flagged
// says whether to expect one, and -1 is to look for one first and then try without. found is
// whether there was a string of text, even an empty one.
struct Revealed { int border = 0; Text text = no_text(); bool found = false; };
static Revealed revealed(const Bytes &data, int flagged)
{
    const Attrs attrs = raw(data);
    const std::vector<int> bits = hidden_bits(attrs);
    size_t from = 0;
    if (flagged && bits.size() >= SPARE && bits[0] == 1 && bits[1] == 0)
        from = 2;
    else if (flagged == 1 || bits.size() < 3
             || std::none_of(attrs.begin(), attrs.end(), [](quint8 b) { return b & FLASH; }))
        return {};
    Revealed out;
    out.border = bits[from] * 4 + bits[from + 1] * 2 + bits[from + 2];
    Bytes found;
    for (size_t i = from + 3; i + 8 <= bits.size(); i += 8) {
        int b = 0;
        for (size_t n = 0; n < 8; ++n)
            b = b * 2 + bits[i + n];
        found += char(b);
    }
    if (found.isEmpty() || u8(found, 0) >= found.size())
        return out;
    if (const auto text = unpack(found.mid(1, u8(found, 0)))) {
        out.text = *text;
        out.found = true;
    }
    return out;
}

// What is hidden in any 768 bytes. flagged is what the tape says about its pictures: see
// flagged_by. 0.5 had no flag, but every square except its three had FLASH on, which is just as
// unlikely by chance.
Steg steg(const Bytes &data, int flagged)
{
    const Attrs attrs = raw(data);
    const QList<int> squares = solid_squares(attrs);
    const std::vector<int> bits = hidden_bits(attrs);
    if (flagged && bits.size() >= SPARE && bits[0] == 1 && bits[1] == 0) {
        const Revealed r = revealed(data, 1);
        int used = 0;
        if (bits.size() >= 13)
            for (int n = 5; n < 13; ++n)
                used = used * 2 + bits[n];
        if (used <= room(attrs) && (r.found || !used)) {
            const auto [name, version] = signature(data);
            return {r.border, r.text, name, version,
                    QString("%1b%2, %3").arg(name.isEmpty() ? "" : name + ", ").arg(r.border).arg(counter(used, attrs))};
        }
    }
    if (bits.size() >= OLD_SPARE) {
        bool rest = true;
        for (int i = 0; i < attrs.size(); ++i)
            rest &= attrs[i] & FLASH || squares.first(OLD_SPARE).contains(i);
        if (rest) {
            const int border = bits[0] * 4 + bits[1] * 2 + bits[2];
            return {border, no_text(), "", "", QString("b%1").arg(border)};
        }
    }
    if (flagged == 0) {                          // 0.6.00 and 0.6.01 had text but no flag
        const Revealed r = revealed(data, 0);
        if (r.found)
            return {r.border, r.text, "", "", QString("b%1").arg(r.border)};
    }
    return {0, no_text(), "", "", "no steg"};
}

static QString binary(int value, int size) { return QString("%1").arg(value, size, 2, QChar('0')); }
static QString hex(const Bytes &b) { return QString::fromLatin1(b.toHex(' ')).toUpper(); }

// What hide would put in a picture, in parts: a string, the same in hex if it is text or a whole
// byte, or in binary if not, and what kind of thing it is.
QList<Part> peek(const Attrs &attrs, int border, const Text &text, QString name, QString version)
{
    const int squares = int(solid_squares(attrs).size());
    const Bytes packed = pack(text);
    if (squares < SPARE)
        return {{QString("This picture needs %1 more solid squares").arg(SPARE - squares), "", -1}};
    const auto [named, signed_] = signs(attrs, int(packed.size()), name);
    name = named ? name : "";
    version = signed_ ? version : "";
    QList<Part> parts;
    int used = 0, count = 0;
    auto add = [&](const QString &words, int bits, const QString &same, const QList<Part> &string = {}) {
        if (!parts.isEmpty())
            parts << Part{", ", "", -1};
        parts << Part{words, same, string.isEmpty() ? BITS0 + count++ % 2 : -1};
        int letters = 0;
        for (Part p : string) {
            if (p.kind < 0)
                p.kind = TEXT0 + letters++ % 2;
            parts << p;
        }
        parts << Part{(string.isEmpty() ? "" : words) + QString(":%1").arg(bits), "", -1};
        used += bits;
    };
    add("[1,0]", 2, "{1 0}");
    add(QString("[%1]").arg(border), 3, "{" + binary(border, 3) + "}");
    if (!packed.isEmpty() || !name.isEmpty() || !version.isEmpty())
        add(QString("[%1]").arg(packed.size()), 8, QString::asprintf("[%02X]", int(packed.size())));
    if (!packed.isEmpty()) {
        QList<Part> string;
        for (const Spelled &s : spelled(packed)) {
            const int b = u8(packed, s.start);
            string << Part{s.words, hex(packed.mid(s.start, s.end - s.start)),
                           b >= 165 ? int(KEYWORD) : b < 32 ? int(CONTROL) : -1};
        }
        add("\"", 8 * int(packed.size()), "", string);
    }
    if (!name.isEmpty() || !version.isEmpty())
        add(QString("[%1]").arg(name.size()), 4, "{" + binary(int(name.size()), 4) + "}");
    if (!name.isEmpty()) {
        QList<Part> string;
        for (QChar c : name)
            string << Part{c, hex(QString(c).toLatin1()), -1};
        add("\"", 7 * int(name.size()), "", string);
    }
    if (!version.isEmpty()) {
        const QStringList v = version.split('.');
        const QString c = binary(v[2].toInt(), 7);
        add("[" + version + "]", 13, QString("[%1 %2 %3'%4]").arg(
            binary(v[0].toInt(), 2), binary(v[1].toInt(), 4), c.left(3), c.mid(3)));
    }
    parts << Part{QString(" == %1/%2 bits").arg(used).arg(squares), "", -1};
    return parts;
}

// ---------------------------------------------------------------- .bin

// 'dir/pic.bin' -> ('dir/pic', -1). Before 0.6.02 the border was in the name too:
// 'dir/pic.b3.bin' -> ('dir/pic', 3).
std::pair<QString, int> split_name(const QString &path)
{
    static const QRegularExpression bin("\\.bin$", QRegularExpression::CaseInsensitiveOption),
        border("\\.b([0-7])$", QRegularExpression::CaseInsensitiveOption);
    const QString base = QString(path).remove(bin);
    const auto m = border.match(base);
    return m.hasMatch() ? std::pair(base.left(m.capturedStart()), m.captured(1).toInt()) : std::pair(base, -1);
}

static Bytes read_file(const QString &path, qint64 most = -1)
{
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly))
        throw FileError(QString("%1: '%2'").arg(f.errorString(), path));
    return most < 0 ? f.readAll() : f.read(most);
}

Picture read_bin(const QString &path)
{
    const Bytes data = read_file(path, SIZE + 1);
    if (data.size() != SIZE)
        throw FileError("Not an attribute file: it must be exactly 768 bytes.");
    const int named = split_name(path).second;
    Picture p;
    p.attrs = shown(data);
    if (named < 0) {
        const Revealed r = revealed(data, 1);
        p.border = r.border;
        p.text = r.text;
        std::tie(p.name, p.version) = signature(data);
        return p;
    }
    const Revealed old = revealed(data, 0);      // if it doesn't match the name, it isn't old
    p.border = named;
    p.text = (old.border == named ? old : revealed(data, 1)).text;
    return p;
}

// ---------------------------------------------------------------- .tap

// The programs on the tapes are loader.*.bas, as text. {n} in a REM is the byte n. Change one of
// those and the tapes change too. LOADER.txt explains them.

static Bytes word(int n) { return Bytes(1, char(n & 255)) + char(n >> 8 & 255); }

// The hidden 5-byte form that follows every number in a BASIC line.
static Bytes number(const Bytes &text)
{
    const double value = text.toDouble();
    if (value == std::floor(value) && value < 65536)
        return Bytes("\x0e\0\0", 3) + word(int(value)) + '\0';
    int exponent;
    const double mantissa = std::frexp(value, &exponent);
    const quint32 bits = quint32(quint64(std::nearbyint(mantissa * 4294967296.0))) & 0x7FFFFFFF;
    Bytes out("\x0e");
    out += char(exponent + 128);
    for (int shift : {24, 16, 8, 0})
        out += char(bits >> shift & 255);
    return out;
}

static Bytes tokenise(const Bytes &source)
{
    static const QList<QPair<Bytes, int>> longest = [] {
        QList<QPair<Bytes, int>> k;
        for (int i = 0; i < keywords().size(); ++i)
            k << qMakePair(keywords()[i].toLatin1(), 165 + i);
        std::stable_sort(k.begin(), k.end(), [](auto &a, auto &b) { return a.first.size() > b.first.size(); });
        return k;
    }();
    Bytes program;
    for (Bytes line : source.split('\n')) {
        if (line.endsWith('\r'))
            line.chop(1);
        if (line.isEmpty())
            continue;
        const qsizetype space = line.indexOf(' ');
        const int line_number = line.left(space).toInt();
        const Bytes text = line.mid(space + 1);
        Bytes out;
        for (qsizetype i = 0; i < text.size();) {
            const char c = text[i];
            auto digit = [&](qsizetype n) { return n < text.size() && isdigit(quint8(text[n])); };
            if (text.sliced(i).startsWith("REM")) {          // the rest is just as it comes
                out += char(165 + keywords().indexOf("REM"));
                i += text.sliced(i).startsWith("REM ") ? 4 : 3;
                while (i < text.size()) {
                    const qsizetype close = text[i] == '{' ? text.indexOf('}', i) : -1;
                    bool ok = false;
                    const int code = close > 0 ? text.mid(i + 1, close - i - 1).toInt(&ok) : 0;
                    out += ok ? char(code) : text[i];
                    i = ok ? close + 1 : i + 1;
                }
            } else if (c == '"' && text.indexOf('"', i + 1) > 0) {
                const qsizetype end = text.indexOf('"', i + 1) + 1;
                out += text.mid(i, end - i);
                i = end;
            } else if (digit(i) || (c == '.' && digit(i + 1))) {
                qsizetype end = i;
                while (digit(end))
                    ++end;
                if (end < text.size() && text[end] == '.' && digit(end + 1))
                    for (++end; digit(end);)
                        ++end;
                out += text.mid(i, end - i) + number(text.mid(i, end - i));
                i = end;
            } else {
                const auto key = std::find_if(longest.begin(), longest.end(), [&](auto &k) {
                    return text.mid(i, k.first.size()) == k.first; });
                if (key != longest.end())
                    out += char(key->second);
                else if (c != ' ')
                    out += c;
                i += key != longest.end() ? key->first.size() : 1;
            }
        }
        out += '\r';
        program += char(line_number >> 8);
        program += char(line_number & 255);
        program += word(int(out.size())) + out;
    }
    return program;
}

static Bytes listing(const QString &name)
{
    static QMap<QString, Bytes> kept;
    if (!kept.contains(name))
        kept[name] = resource("loader." + name + ".bas");
    return kept[name];
}

// The machine code in a listing's first line, after NICE TRY and ENTER
static Bytes first_code(const QString &name)
{
    static QMap<QString, Bytes> kept;
    if (!kept.contains(name)) {
        const Bytes line = tokenise(listing(name).split('\n').first());
        const qsizetype start = line.indexOf("NICE TRY \r") + 10;
        kept[name] = line.mid(start, line.size() - start - 1);
    }
    return kept[name];
}
constexpr int LOAD_SIZE = 13;                    // the routine that every loader starts with

static Bytes tap_block(int flag, const Bytes &data)
{
    int check = flag;
    for (char b : data)
        check ^= quint8(b);
    return word(int(data.size()) + 2) + char(flag) + data + char(check);
}

// A BASIC program that runs itself, as two tape blocks.
static Bytes program(const Bytes &basic, const Bytes &name, int start)
{
    const Bytes size = word(int(basic.size()));
    return tap_block(0, Bytes(1, '\0') + name + size + word(start) + size) + tap_block(255, basic);
}

// loader names, exactly 10 bytes each: control codes, letters and keyword tokens
static const Bytes MAIN_NAME = "zxattr 700";     // never seen. zxattr can tell from it what is on the tape
static const Bytes FAST_NAME("\x16\x15\x0a\x14\x01\x12\x01\x20\xdb\xef", 10);                // FLASH LOAD
Bytes input_name() { return Bytes("\x16\x00\x09\xe3\xee\x08.txt", 10); }                     // READ INPUT.txt

// The loader, then any number of pictures. loading makes it a slideshow, where L works.
Bytes demo_tap(const QList<Picture> &pictures, bool loading)
{
    static QMap<QString, Bytes> kept;            // the program takes a while to put together
    const QString which = !loading ? "demo" : pictures.size() > 1 ? "slideshow" : "slideshow.one";
    if (!kept.contains(which)) {
        Bytes source = listing(loading ? "slideshow" : "demo");
        if (which == "slideshow.one") {          // nothing more to load, so it doesn't say so
            QList<Bytes> lines = source.split('\n');
            lines.removeIf([](const Bytes &l) {
                return l.startsWith("150 ") || l.startsWith("160 ") || l.startsWith("435 "); });
            source = lines.join('\n');
        }
        kept[which] = program(tokenise(listing("boot")), input_name(), 0)
            + tap_block(PICTURE_ID, resource("reelmouth.bin")) + program(tokenise(source), MAIN_NAME, 10);
    }
    Bytes out = kept[which];
    for (const Picture &p : pictures)
        out += tap_block(PICTURE_ID, hide(p));
    return out;
}

// The picture, as quickly as possible. loader is "steg" to print the text, "attr" to leave that out
// of the program, as 0.5 did, and "auto" to see if there is any. The picture is the same whichever
// it is, except that one without room for the flag is done the way 0.5 did it.
Bytes fast_tap(const Picture &p, const QString &loader)
{
    const bool words = loader == "steg" || (loader == "auto" && !pack(p.text).isEmpty());
    const bool old = solid_squares(p.attrs).size() < SPARE && !words;
    const Bytes hidden = old ? hide_border(p.attrs, p.border) : hide(p);
    Bytes source = listing(words ? "fast.steg" : "fast");
    source.replace("BORDER VAL \"0\"", "BORDER VAL \"" + Bytes::number(p.border) + "\"");
    return program(tokenise(source), FAST_NAME, 0) + tap_block(PICTURE_ID, hidden);
}

// How long a .tap takes to load, with a second between blocks.
double tape_seconds(const Bytes &tap)
{
    double total = 0;
    for (qsizetype at = 0; at < tap.size();) {
        const int size = u8(tap, at) | u8(tap, at + 1) << 8;
        qint64 ones = 0;
        for (qsizetype i = at + 2; i < at + 2 + size; ++i)
            ones += qPopulationCount(quint8(tap[i]));
        total += (u8(tap, at + 2) >= 128 ? 3223 : 8063) * 2168.0 + 1402 + (size * 8 + ones) * 1710.0;
        at += 2 + size;
        total += at < tap.size() ? 3500000 : 0;
    }
    return total / 3500000;
}

// ---------------------------------------------------------------- .tzx

static const Bytes TZX_HEADER("ZXTape!\x1a", 8);
constexpr double FULL_PILOT = 5.0;
constexpr int SHORT_PAUSE = 50;
constexpr int PICTURE_PAUSE = 3000;              // in a slideshow, so that there is time to press L
// A Spectrum Next's Pi often fails to play a file under 16K, so those can have padding
constexpr int BIG_ENOUGH = 16384, PADDING = 20000;

// The same bytes as a .tap, with shorter pilot tones and gaps. first is the seconds of tone at the
// start, if that is different.
Bytes make_tzx(const Bytes &tap, const QString &title, double pilot, double first, QList<int> pauses, bool pad)
{
    Bytes text;
    for (char32_t c : title.toUcs4())
        text += c < 128 ? char(c) : '?';
    text.truncate(200);
    const Bytes info = Bytes("\1\0", 2) + char(text.size()) + text;
    Bytes out = TZX_HEADER + Bytes("\x01\x14\x32", 3) + word(int(info.size())) + info;
    for (qsizetype at = 0; at < tap.size();) {
        const int size = u8(tap, at) | u8(tap, at + 1) << 8;
        const int tone = int(std::nearbyint((at || first < 0 ? pilot : first) * 3500000 / 2168));
        out += '\x11';                           // a "turbo" block, but with the ROM's own bit timings
        for (int n : {2168, 667, 735, 855, 1710, tone})
            out += word(n);
        out += '\x08';
        out += word(pauses.isEmpty() ? SHORT_PAUSE : pauses.takeFirst()) + word(size) + '\0';
        out += tap.mid(at + 2, size);
        at += 2 + size;
    }
    if (pad && out.size() < BIG_ENOUGH)          // players skip "custom information"
        out += "\x35zxattr padding  " + word(PADDING) + word(0) + Bytes(PADDING, '\0');
    return out;
}

Bytes demo_tzx(const Bytes &tap, const QString &title, int pictures, double pilot, bool pad)
{
    return make_tzx(tap, title, pilot, FULL_PILOT,
                    QList<int>(5, SHORT_PAUSE) + QList<int>(pictures - 1, PICTURE_PAUSE), pad);
}

static Block read_block(const Bytes &block, int size)
{
    if (block.size() < size)
        return {u8(block, 0), "", block.mid(1), "cut off"};
    int check = 0;
    for (char b : block)
        check ^= quint8(b);
    return {u8(block, 0), "", block.mid(1, block.size() - 2), check ? "bad" : "yes"};
}

static QList<Block> tap_blocks(const Bytes &raw)
{
    QList<Block> blocks;
    for (qsizetype at = 0; at + 2 <= raw.size();) {
        const int size = u8(raw, at) | u8(raw, at + 1) << 8;
        const Bytes block = raw.mid(at + 2, size);
        if (!block.isEmpty() && size >= 2)
            blocks << read_block(block, size);
        at += 2 + size;
    }
    return blocks;
}

static QList<Block> tzx_blocks(const Bytes &raw)
{
    // How to step over the blocks that hold no data we can use:
    // ID: fixed bytes, where in them a count starts, bytes in the count, size of each item
    struct Skip { int fixed, where = 0, bytes = 0, item = 0; };
    static const QMap<int, Skip> skip{
        {0x12, {4}}, {0x13, {1, 0, 1, 2}}, {0x15, {8, 5, 3, 1}}, {0x16, {0, 0, 4, 1}}, {0x17, {0, 0, 4, 1}},
        {0x20, {2}}, {0x21, {1, 0, 1, 1}}, {0x22, {0}}, {0x23, {2}}, {0x24, {2}}, {0x25, {0}},
        {0x26, {2, 0, 2, 2}}, {0x27, {0}}, {0x28, {2, 0, 2, 1}}, {0x30, {1, 0, 1, 1}}, {0x31, {2, 1, 1, 1}},
        {0x32, {2, 0, 2, 1}}, {0x33, {1, 0, 1, 3}}, {0x34, {8}}, {0x35, {20, 16, 4, 1}}, {0x40, {4, 1, 3, 1}},
        {0x5A, {9}}};
    auto count = [&](qsizetype where, int size) {
        qint64 n = 0;
        for (int i = 0; i < size && where + i < raw.size(); ++i)
            n |= qint64(u8(raw, where + i)) << 8 * i;
        return n;
    };
    QList<Block> blocks;
    for (qsizetype at = 10; at < raw.size();) {
        const int kind = u8(raw, at++);
        if (kind == 0x10 || kind == 0x11 || kind == 0x14) {
            const qint64 size = kind == 0x10 ? count(at + 2, 2) : kind == 0x11 ? count(at + 15, 3) : count(at + 7, 3);
            const qsizetype start = at + (kind == 0x10 ? 4 : kind == 0x11 ? 18 : 10);
            at = start + size;
            const Bytes block = start < raw.size() ? raw.mid(start, size) : Bytes();
            if (!block.isEmpty() && kind == 0x14)
                blocks << Block{-1, "pure data", block, block.size() == size ? "-" : "cut off"};
            else if (!block.isEmpty() && size >= 2)
                blocks << read_block(block, int(size));
            continue;
        }
        if (kind == 0x15 || kind == 0x18 || kind == 0x19)
            blocks << Block{-1, kind == 0x19 ? "encoded" : "recording", "", "can't read"};
        // anything not listed starts with its length in 4 bytes: a rule of the format
        const Skip s = skip.value(kind, Skip{4, 0, 4, 1});
        at += s.fixed + count(at + s.where, s.bytes) * s.item;
    }
    return blocks;
}

// The colour in a program's first BORDER: a digit, VAL "digit", or our LET e=digit.
static int basic_border(const Bytes &program)
{
    for (qsizetype i = 0; i < program.size(); ++i) {
        qsizetype n = u8(program, i) == 0xe7 ? i + 1 : program.mid(i, 3) == "\xf1" "e=" ? i + 3 : 0;
        if (!n)
            continue;
        const bool val = program.mid(n, 2) == "\xb0\"";
        n += val ? 2 : 0;
        if (n + 1 < program.size() && program[n] >= '0' && program[n] <= '7' && program[n + 1] == (val ? '"' : '\x0e'))
            return program[n] - '0';
    }
    return 0;
}

static int little(const Bytes &b, int i) { return u8(b, i) | u8(b, i + 1) << 8; }

// For each block, whether the program before it flags its pictures: 1 from 0.6.02 on, 0 before
// that, and -1 if it isn't one of ours. Fast tapes that don't print text had no flag before 0.7.11,
// but the program says what the border is. If the flag is there and the border after it is right,
// then it is a flag.
QList<int> flagged_by(const QList<Block> &blocks)
{
    static const QRegularExpression ours("^zxattr (\\d{3}|   )$");
    const Bytes load = first_code("boot").left(LOAD_SIZE), decoder = first_code("boot").mid(LOAD_SIZE + 12),
                text = first_code("fast.steg").mid(LOAD_SIZE);
    QList<int> out;
    Bytes header;
    int flagged = -1, edge = -1;
    for (const Block &b : blocks) {
        if (edge < 0 || b.data.size() != SIZE) {
            out << flagged;
        } else {
            const std::vector<int> bits = hidden_bits(raw(b.data));
            out << (bits.size() >= 2 && bits[0] && !bits[1] && revealed(b.data, 1).border == edge);
        }
        if (!header.isEmpty() && b.flag == 255 && header[0] == 0 && little(header, 11) == b.data.size()
            && b.state == "yes") {
            edge = -1;
            const auto m = ours.match(QString::fromLatin1(header.mid(1, 10)));
            if (m.hasMatch()) {                  // before 0.6.02 it didn't give a number
                flagged = m.captured(1) >= "602";
            } else if (b.data.contains(decoder)) {           // the first of two programs: no idea yet
                flagged = -1;
            } else if (b.data.contains(load)) {
                flagged = b.data.contains(text);
                edge = flagged ? -1 : basic_border(b.data);
            }
        }
        header = b.flag == 0 && b.data.size() == 17 && b.state == "yes" ? b.data : Bytes();
    }
    return out;
}

// The likeliest picture on a tape, and how many there are.
std::pair<Picture, int> find_picture(const QList<Block> &blocks)
{
    constexpr int BORDER_MARK = 66;              // older tapes kept the border in a CODE header
    struct Header { int type, length, start, border; bool code; };
    std::optional<Header> header;
    QList<QPair<int, Picture>> found;
    int border = 0;
    bool damaged = false;
    static const Attrs reelmouth = shown(resource("reelmouth.bin"));
    const QList<int> flags = flagged_by(blocks);
    for (qsizetype i = 0; i < blocks.size(); ++i) {
        const Block &b = blocks[i];
        const Bytes &data = b.data;
        const int flagged = flags[i];
        const bool good = b.state == "yes";
        damaged |= b.state == "cut off";
        // a header only counts if its length matches the block that follows it
        std::optional<Header> owner;
        if (header && header->length == data.size())
            owner = header;
        header.reset();
        if (b.flag == 0 && data.size() == 17 && good) {
            header = Header{u8(data, 0), little(data, 11), little(data, 13),
                            u8(data, 16) == BORDER_MARK ? u8(data, 15) & 7 : 0, u8(data, 16) == PICTURE_ID};
        } else if (b.flag == PICTURE_ID && data.size() == SIZE && good) {
            Picture p;
            p.attrs = shown(data);
            const Revealed r = revealed(data, flagged);
            p.border = r.border;
            p.text = r.text;
            if (flagged)
                std::tie(p.name, p.version) = signature(data);
            found << qMakePair(p.attrs == reelmouth ? 0 : 4, p);     // he only counts if there is nothing else
        } else if (b.flag == 255 || b.flag == PICTURE_ID) {
            if (owner && owner->type == 0 && good)
                border = basic_border(data);
            if ((data.size() != SIZE && data.size() != 9 * SIZE) || (owner && owner->type <= 2))
                continue;
            if (!good) {
                damaged = true;
                continue;
            }
            const int start = data.size() == SIZE ? 22528 : 16384;
            const int likely = !owner ? 2 : owner->type == 3 && owner->start == start ? 3 : 1;
            Picture p;
            p.attrs = shown(data.last(SIZE));
            if (data.size() == SIZE) {           // older tapes had it in the BASIC or header
                const bool ours = owner && owner->code;
                const Revealed r = revealed(data, ours || flagged == 0 ? flagged : 1);
                p.border = r.border ? r.border : owner ? owner->border : border;
                if (ours) {
                    p.text = r.text;
                    if (flagged)
                        std::tie(p.name, p.version) = signature(data);
                }
            }
            found << qMakePair(likely, p);
        }
    }
    const int real = int(std::count_if(found.begin(), found.end(), [](auto &f) { return f.first; }));
    if (found.isEmpty() || (damaged && !real))
        throw NoPicture(damaged ? "The picture on this tape is damaged." : "There is no picture on this tape.");
    const auto best = std::max_element(found.begin(), found.end(), [](auto &a, auto &b) { return a.first < b.first; });
    return {best->second, std::max(real, 1)};    // the first of the best
}

QList<Block> read_tape(const QString &path)
{
    const Bytes raw = read_file(path);
    const QList<Block> blocks = raw.startsWith(TZX_HEADER) ? tzx_blocks(raw) : tap_blocks(raw);
    if (blocks.isEmpty())
        throw FileError("This is not a tape file, or there is no data on it.");
    return blocks;
}

// The name in a tape's first header, if it is one.
Bytes tap_name(const Bytes &raw)
{
    const QList<Block> blocks = raw.startsWith(TZX_HEADER) ? tzx_blocks(raw) : tap_blocks(raw.left(64));
    return !blocks.isEmpty() && blocks[0].flag == 0 && blocks[0].data.size() == 17 ? blocks[0].data.mid(1, 10) : Bytes();
}

bool is_tape(const QString &path)
{
    return path.endsWith(".tap", Qt::CaseInsensitive) || path.endsWith(".tzx", Qt::CaseInsensitive);
}

QString picture_name(const QString &path)
{
    static const QRegularExpression ending("(\\.(demo|fast|input|fchr|full))?\\.(tap|tzx)$",
                                           QRegularExpression::CaseInsensitiveOption);
    const QString name = QFileInfo(path).fileName();
    return is_tape(path) ? QString(name).remove(ending) : split_name(name).first;
}

// A block's row in the browser's table: type, name, length, start, state. Our pictures have no
// names, so it says what is hidden in them.
QStringList describe_block(const Block &b, int flagged)
{
    static const QStringList types{"Program", "Numbers", "Characters", "Code"};
    if (b.flag == 0 && b.data.size() == 17) {
        Bytes name = b.data.mid(1, 10);
        while (name.endsWith(' '))
            name.chop(1);
        QString words;
        for (const Spelled &s : spelled(name))
            words += s.words;
        const int type = u8(b.data, 0), start = little(b.data, 13);
        // a program that starts at 32768 or more doesn't start by itself
        const bool starts = (type == 0 && start < 32768) || type == 3;
        return {type < 4 ? types[type] : QString("Type %1").arg(type), words, QString::number(little(b.data, 11)),
                starts ? QString::number(start) : "-", b.state};
    }
    const QString kind = b.flag < 0 ? b.kind : b.flag == 255 ? "data" : b.flag == PICTURE_ID ? "picture"
                                                                       : QString("flag %1").arg(b.flag);
    const bool ours = b.flag == PICTURE_ID && b.data.size() == SIZE && b.state == "yes";
    return {kind, ours ? steg(b.data, flagged).summary : "-", QString::number(b.data.size()), "-", b.state};
}

// ---------------------------------------------------------------- .gif

// GIF-flavoured LZW, packed into sub-blocks.
static Bytes lzw(const Bytes &pixels, int bits)
{
    const int clear = 1 << bits, end = clear + 1;
    Bytes out;
    quint32 acc = 0;
    int held = 0, width = bits + 1, next = end + 1;
    std::vector<int> table(4096 << bits, -1);
    auto emit_code = [&](int code) {
        acc |= quint32(code) << held;
        held += width;
        for (; held >= 8; held -= 8, acc >>= 8)
            out += char(acc & 255);
    };
    emit_code(clear);
    int prefix = u8(pixels, 0);
    for (qsizetype i = 1; i < pixels.size(); ++i) {
        const int p = u8(pixels, i);
        int &code = table[size_t(prefix) << bits | p];
        if (code >= 0) {
            prefix = code;
            continue;
        }
        emit_code(prefix);
        if (next < 4096) {
            code = next;
            if (next == 1 << width)
                ++width;
            ++next;
        } else {
            emit_code(clear);
            std::fill(table.begin(), table.end(), -1);
            width = bits + 1;
            next = end + 1;
        }
        prefix = p;
    }
    emit_code(prefix);
    if (next == 1 << width && width < 12)        // the decoder adds one more entry after that code
        ++width;
    emit_code(end);
    if (held)
        out += char(acc & 255);
    Bytes blocks;
    for (qsizetype i = 0; i < out.size(); i += 255) {
        const Bytes chunk = out.mid(i, 255);
        blocks += char(chunk.size());
        blocks += chunk;
    }
    return blocks + '\0';
}

// The picture as 192 lines of 256 palette indexes, for one half of the flash.
std::vector<Bytes> pixel_rows(const Attrs &attrs, Layer layer, const Text &text)
{
    std::vector<Bytes> out(ROWS * 8, Bytes(COLS * 8, '\0'));
    for (int i = 0; i < SIZE; ++i) {
        const int back = layer_colour(attrs[i], layer), fore = layer_colour(attrs[i], other(layer));
        const auto shape = glyph(text[i]);
        for (int y = 0; y < 8; ++y)
            for (int x = 0; x < 8; ++x)
                out[i / COLS * 8 + y][i % COLS * 8 + x] = char(shape[y] >> (7 - x) & 1 ? fore : back);
    }
    return out;
}

Bytes make_gif(const Picture &p, int scale)
{
    const int bx = 32 * scale, by = 24 * scale, w = COLS * 8 * scale + 2 * bx, h = ROWS * 8 * scale + 2 * by;
    Bytes gif = "GIF89a" + word(w) + word(h) + '\xf3' + char(p.border) + '\0';
    for (int i = 0; i < 16; ++i)
        for (int shift : {16, 8, 0})
            gif += char(rgb(i) >> shift & 255);
    gif += Bytes("\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00", 19);
    const Bytes side(bx, char(p.border)), edge(w * by, char(p.border));
    for (Layer layer : {PAPER, INK}) {
        Bytes pixels = edge;
        for (const Bytes &row : pixel_rows(p.attrs, layer, p.text)) {
            Bytes wide;
            for (char c : row)
                wide += Bytes(scale, c);
            pixels += (side + wide + side).repeated(scale);
        }
        pixels += edge;
        gif += "\x21\xf9\x04\x04" + word(int(std::nearbyint(FLASH_SECONDS * 100))) + word(0);
        gif += '\x2c' + word(0) + word(0) + word(w) + word(h) + '\0';
        gif += '\x04' + lzw(pixels, 4);
    }
    return gif + ';';
}

// ---------------------------------------------------------------- drawing

QList<QPoint> line_cells(QPoint a, QPoint b)
{
    int x0 = a.x(), y0 = a.y();
    const int dx = std::abs(b.x() - x0), dy = -std::abs(b.y() - y0);
    const int sx = x0 < b.x() ? 1 : -1, sy = y0 < b.y() ? 1 : -1;
    int err = dx + dy;
    QList<QPoint> cells;
    for (;;) {
        cells << QPoint(x0, y0);
        if (cells.last() == b)
            return cells;
        const int e2 = 2 * err;
        if (e2 >= dy) {
            err += dy;
            x0 += sx;
        }
        if (e2 <= dx) {
            err += dx;
            y0 += sy;
        }
    }
}

QList<QPoint> rect_cells(QPoint a, QPoint b, bool filled)
{
    const auto [x0, x1] = std::minmax({a.x(), b.x()});
    const auto [y0, y1] = std::minmax({a.y(), b.y()});
    QList<QPoint> cells;
    for (int y = y0; y <= y1; ++y)
        for (int x = x0; x <= x1; ++x)
            if (filled || x == x0 || x == x1 || y == y0 || y == y1)
                cells << QPoint(x, y);
    return cells;
}

// The ellipse that fits in a box. A square box makes a circle.
QList<QPoint> ellipse_cells(QPoint a, QPoint b, bool filled)
{
    const int x0 = std::min(a.x(), b.x()), y0 = std::min(a.y(), b.y());
    const int w = std::abs(a.x() - b.x()) + 1, h = std::abs(a.y() - b.y()) + 1;
    auto within = [&](int i, int j) {
        if (i < 0 || i >= w || j < 0 || j >= h)
            return false;
        // how far from the middle. The middle of each side always counts, or a thin one wouldn't
        // reach its box
        const double x = std::abs(i + 0.5 - w / 2.0), y = std::abs(j + 0.5 - h / 2.0);
        const double p = x / (w / 2.0), q = y / (h / 2.0);
        return p * p + q * q <= 1 || (x <= 0.5 && (j == 0 || j == h - 1)) || (y <= 0.5 && (i == 0 || i == w - 1));
    };
    QList<QPoint> cells;
    for (int j = 0; j < h; ++j)
        for (int i = 0; i < w; ++i)
            if (within(i, j) && (filled || !(within(i - 1, j) && within(i + 1, j) && within(i, j - 1) && within(i, j + 1))))
                cells << QPoint(x0 + i, y0 + j);
    return cells;
}

// The patch of matching colour around a cell. Every layer given must match.
Cells connected(const Attrs &attrs, const QList<Layer> &layers, QPoint from, bool diagonal)
{
    auto seen = [&](QPoint p) {                  // what the eye sees: bright black is black
        int all = 0;
        for (Layer layer : layers) {
            const int c = layer_colour(attrs[at(p)], layer);
            all = all * 16 + (c & 7 ? c : 0);
        }
        return all;
    };
    QList<QPoint> steps{{1, 0}, {-1, 0}, {0, 1}, {0, -1}}, stack{from};
    if (diagonal)
        steps += {{1, 1}, {1, -1}, {-1, 1}, {-1, -1}};
    Cells found{from};
    const int target = seen(from);
    while (!stack.isEmpty()) {
        const QPoint p = stack.takeLast();
        for (QPoint step : steps)
            if (const QPoint n = p + step; on_screen(n) && !found.contains(n) && seen(n) == target) {
                found << n;
                stack << n;
            }
    }
    return found;
}
