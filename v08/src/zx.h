// zxattr v0.8 - everything that isn't a window: pictures, text, the steg, and every kind of file.
// Attribute byte: FLASH(7) BRIGHT(6) PAPER(5-3) INK(2-0). FLASH is always set.
#pragma once
#include <QByteArray>
#include <QList>
#include <QMap>
#include <QPair>
#include <QPoint>
#include <QSet>
#include <QString>
#include <QStringList>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

inline const char *const VERSION = "0.8.18";
constexpr int COLS = 32, ROWS = 24, SIZE = COLS * ROWS;
constexpr int FLASH = 0x80, BRIGHT = 0x40;
constexpr double FLASH_SECONDS = 16 / 50.0;     // the ULA swaps every 16 frames at 50Hz
inline const char *const NAMES[8] = {"black", "blue", "red", "magenta", "green", "cyan", "yellow", "white"};
inline const char *const SHORT[8] = {"Blk", "Blu", "Red", "Mag", "Grn", "Cyn", "Yel", "Wht"};

using Bytes = QByteArray;
inline int u8(const Bytes &b, qsizetype i) { return quint8(b.at(i)); }

enum Layer { PAPER, INK };
inline Layer other(Layer l) { return l == PAPER ? INK : PAPER; }
inline const char *layer_name(Layer l) { return l == PAPER ? "paper" : "ink"; }

// A picture's squares, and its text: what has been printed in each square. A square's string is
// empty for nothing, and " " for a space that comes with a keyword, which looks the same as
// nothing on a Spectrum, but not here. Characters are 33-127, and block graphics 128-143.
// Characters printed over each other with OVER 1 share a square.
using Attrs = QList<quint8>;
using Text = QList<std::string>;
Attrs blank_attrs();
const Text &no_text();
bool any_text(const Text &);

struct Picture {
    Attrs attrs = blank_attrs();
    int border = 0;
    Text text = no_text();
    QString name, version;
    bool same(const Picture &o) const        // the version is only what last saved it
    { return border == o.border && name == o.name && attrs == o.attrs && text == o.text; }
};

struct FileError : std::runtime_error {
    explicit FileError(const QString &s) : std::runtime_error(s.toStdString()) {}
    QString text() const { return QString::fromUtf8(what()); }
};
struct NoRoom : FileError { using FileError::FileError; };
struct NoPicture : FileError { using FileError::FileError; };

// colours
quint32 rgb(int index);                          // 0-7, or 8-15 for the BRIGHT versions
int layer_colour(int attr, Layer layer);
int set_layer(int attr, Layer layer, int colour, int bright = -1);       // -1 leaves it alone

// text
std::string printed_over(const std::string &square, int code);
std::array<quint8, 8> glyph(const std::string &square);
constexpr char SPACE_MARK = 1;                   // not a character: how the editor shows a space
const QStringList &keywords();                   // token 165 on
std::string spoken(int token, bool spaced);
Bytes pack(const Text &);
std::optional<Text> unpack(const Bytes &, QList<QList<int>> *makers = nullptr);
Text respaced(const Text &);
struct Spelled { QString words; int start, end; };
QList<Spelled> spelled(const Bytes &);
using Cells = QSet<QPoint>;                      // QPoint(column, row)
struct Printing { int first, last; Cells squares; };     // parts, up to but not including last
QList<Printing> printing(const Bytes &);

// the steg
constexpr int SPARE = 5, NAME_LIMIT = 15, OLD_SPARE = 3;
inline const char *const LOST = "Some text will be lost";
Attrs shown(const Bytes &);
Attrs shown(const Attrs &);
Bytes as_bytes(const Attrs &);
QList<int> solid_squares(const Attrs &);
int room(const Attrs &);
QString counter(int used, const Attrs &);
Text trimmed(const Attrs &, const Text &);
QString clean_name(const QString &);
std::pair<bool, bool> signs(const Attrs &, int used, const QString &name);
struct Plots { int plotted, safe, most; };
Plots plots(const Attrs &, int used, const QString &name);
QString badge(const QString &version);
void need_solid(const Attrs &, int wanted);
Bytes hide(const Picture &);
struct Steg { int border = 0; Text text = no_text(); QString name, version, summary; };
Steg steg(const Bytes &data, int flagged);       // 1, 0, or -1 if nobody knows
struct Part { QString words, same; int kind; };  // kind is one of these, or -1
enum { BITS0, BITS1, CONTROL, KEYWORD, TEXT0, TEXT1 };
QList<Part> peek(const Attrs &, int border, const Text &, QString name, QString version);

// files
Picture read_bin(const QString &path);
std::pair<QString, int> split_name(const QString &path);         // -1 if there is no border in it
constexpr int PICTURE_ID = 188;
constexpr double PILOT = 1.6, LEAST_PILOT = 1.4, MOST_PILOT = 5.0;
struct Block { int flag; QString kind; Bytes data; QString state; };     // flag is -1 if kind is set
QList<Block> read_tape(const QString &path);
QList<int> flagged_by(const QList<Block> &);
std::pair<Picture, int> find_picture(const QList<Block> &);
QStringList describe_block(const Block &, int flagged);
Bytes demo_tap(const QList<Picture> &, bool loading = false);
Bytes fast_tap(const Picture &, const QString &loader = "auto");
double tape_seconds(const Bytes &tap);
Bytes make_tzx(const Bytes &tap, const QString &title, double pilot = PILOT, double first = -1,
               QList<int> pauses = {}, bool pad = true);
Bytes demo_tzx(const Bytes &tap, const QString &title, int pictures = 1, double pilot = PILOT, bool pad = true);
Bytes make_gif(const Picture &, int scale = 2);
Bytes resource(const QString &name);
Bytes input_name();                              // what a demo's first header is called
Bytes tap_name(const Bytes &raw);
bool is_tape(const QString &path);
QString picture_name(const QString &path);

// drawing
QList<QPoint> line_cells(QPoint a, QPoint b);
QList<QPoint> rect_cells(QPoint a, QPoint b, bool filled);
QList<QPoint> ellipse_cells(QPoint a, QPoint b, bool filled);
Cells connected(const Attrs &, const QList<Layer> &, QPoint, bool diagonal = false);
inline bool on_screen(QPoint p) { return p.x() >= 0 && p.x() < COLS && p.y() >= 0 && p.y() < ROWS; }
inline int at(QPoint p) { return p.y() * COLS + p.x(); }
std::vector<Bytes> pixel_rows(const Attrs &, Layer, const Text &);       // 192 of 256 colours
