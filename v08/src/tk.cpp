#include "ask.h"
#include "tk.h"
#include <QMouseEvent>
#include <QPainter>
#include <QVBoxLayout>
#include <cmath>

int even_round(double v) { return int(std::nearbyint(v)); }

// ---------------------------------------------------------------- icons

namespace {
using Shape = QList<QPointF>;
struct Piece { bool adds; Shape shape; };        // or cuts it out of what is there so far

Shape rect(double x0, double y0, double x1, double y1) { return {{x0, y0}, {x1, y0}, {x1, y1}, {x0, y1}}; }

Shape disc(double x, double y, double r, int steps = 20)
{
    Shape s;
    for (int i = 0; i < steps; ++i) {
        const double a = 2 * M_PI * i / steps;
        s << QPointF(x + r * std::cos(a), y + r * std::sin(a));
    }
    return s;
}

// A straight line of some thickness, with square ends.
Shape bar(double x0, double y0, double x1, double y1, double width)
{
    const double length = std::hypot(x1 - x0, y1 - y0);
    const double dx = (y1 - y0) / length * width / 2, dy = (x0 - x1) / length * width / 2;
    return {{x0 + dx, y0 + dy}, {x1 + dx, y1 + dy}, {x1 - dx, y1 - dy}, {x0 - dx, y0 - dy}};
}

// Drawn on a 24 x 24 grid
const QMap<QString, QList<Piece>> &icons()
{
    static const auto all = [] {
        QMap<QString, QList<Piece>> i;
        constexpr bool add = true, cut = false;
        i["paper"] = {{add, {{4, 1}, {14, 1}, {20, 7}, {20, 23}, {4, 23}}}, {cut, bar(13.6, 1, 13.6, 8.1, 1.4)},
                      {cut, bar(13, 7.6, 20, 7.6, 1.4)}, {cut, rect(7, 11, 17, 12.5)}, {cut, rect(7, 14.7, 17, 16.2)},
                      {cut, rect(7, 18.4, 13, 19.9)}};
        i["ink"] = {{add, {{12, 23}, {5, 11}, {8.6, 4.6}, {15.4, 4.6}, {19, 11}}}, {add, rect(8, 1, 16, 3.4)},
                    {cut, bar(12, 23, 12, 12, 1.5)}, {cut, disc(12, 11, 2.1)}};
        i["pencil"] = {{add, bar(6.6, 17.4, 20, 4, 6)}, {add, {{2, 22}, {4.4, 15.2}, {8.8, 19.6}}},
                       {cut, bar(4.1, 14.9, 9.1, 19.9, 1.1)}, {cut, bar(14, 5.6, 18.4, 10, 1.3)}};
        i["line"] = {{add, bar(3.5, 20.5, 20.5, 3.5, 2.8)}};
        i["rectangle"] = {{add, rect(2, 4, 22, 20)}, {cut, rect(4.4, 6.4, 19.6, 17.6)}};
        i["circle"] = {{add, disc(12, 12, 10, 40)}, {cut, disc(12, 12, 7.6, 40)}};
        i["fill"] = {{add, {{2, 12}, {10.5, 3.5}, {19, 12}, {10.5, 20.5}}}, {cut, {{5.2, 11.4}, {10.5, 6.1}, {15.8, 11.4}}},
                     {add, bar(5.5, 1, 11, 7, 1.8)}, {add, disc(20.6, 18.6, 2.6)},
                     {add, {{20.6, 12.4}, {18.3, 17.6}, {22.9, 17.6}}}};
        i["replace"] = {{add, rect(1, 1, 10.5, 10.5)}, {cut, rect(3, 3, 8.5, 8.5)}, {add, rect(13.5, 13.5, 23, 23)},
                        {add, rect(13, 4.6, 19.4, 6.8)}, {add, rect(17.2, 4.6, 19.4, 9)},
                        {add, {{14.8, 8}, {21.8, 8}, {18.3, 12.2}}}};
        i["erase"] = {{add, bar(5.4, 14.6, 16.6, 3.4, 9.6)}, {cut, bar(4.6, 8, 13.2, 16.6, 1.4)},
                      {add, rect(3, 20.6, 21.5, 22.6)}};
        for (double x : {2., 7.35, 12.65, 18.})
            for (double y : {3., 18.8})
                i["select"] << Piece{add, rect(x, y, x + 4, y + 2.2)};
        for (double x : {2., 19.8})
            for (double y : {3., 7.5, 12.9, 17.4})
                i["select"] << Piece{add, rect(x, y, x + 2.2, y + 3.6)};
        i["flash"] = {{add, {{14.5, 1}, {4.5, 13.6}, {11, 13.6}, {8.5, 23}, {19.5, 9.4}, {13, 9.4}}}};
        i["stop"] = {{add, rect(4, 4, 20, 20)}};
        i["grid"] = {{add, rect(7, 2, 9.2, 22)}, {add, rect(14.8, 2, 17, 22)}, {add, rect(2, 7, 22, 9.2)},
                     {add, rect(2, 14.8, 22, 17)}};
        i["text"] = {{add, rect(3, 2.5, 21, 6.5)}, {add, rect(3, 2.5, 5.6, 9.5)}, {add, rect(18.4, 2.5, 21, 9.5)},
                     {add, rect(10, 2.5, 14, 21.5)}, {add, rect(7.6, 19, 16.4, 21.5)}};
        // a ghost of our own: arms up, saying boo
        i["ghost"] = {{add, disc(12, 9.5, 7.6, 32)}, {add, rect(4.4, 9.5, 19.6, 19.6)}, {add, disc(6.95, 19.6, 2.55)},
                      {add, disc(12, 19.6, 2.55)}, {add, disc(17.05, 19.6, 2.55)}, {add, bar(5, 14.6, 1.6, 10.6, 2.8)},
                      {add, bar(19, 14.6, 22.4, 10.6, 2.8)}, {cut, disc(9.2, 8.6, 1.5)}, {cut, disc(14.8, 8.6, 1.5)},
                      {cut, disc(12, 13.4, 2)}};
        i["save"] = {{add, {{2, 2}, {17.6, 2}, {22, 6.4}, {22, 22}, {2, 22}}}, {cut, rect(6.4, 2, 16, 8.6)},
                     {add, rect(12, 3, 14.4, 7.4)}, {cut, rect(5.6, 12, 18.4, 22)}, {add, rect(7.4, 14.2, 16.6, 15.6)},
                     {add, rect(7.4, 17.4, 16.6, 18.8)}};
        i["clear"] = {{add, rect(9, 1, 15, 3.4)}, {add, rect(2.5, 3.4, 21.5, 6)},
                      {add, {{4.4, 7.8}, {19.6, 7.8}, {18.2, 23}, {5.8, 23}}}, {cut, rect(8.2, 10.6, 9.8, 20.4)},
                      {cut, rect(11.2, 10.6, 12.8, 20.4)}, {cut, rect(14.2, 10.6, 15.8, 20.4)}};
        i["load"] = {{add, {{1, 4}, {9, 4}, {11.4, 6.8}, {22, 6.8}, {22, 21}, {1, 21}}}, {cut, rect(1, 9.4, 22, 10.8)}};
        i["left"] = {{add, {{1, 12}, {12, 2}, {12, 22}}}, {add, rect(11, 8.6, 23, 15.4)}};
        i["right"] = {{add, {{23, 12}, {12, 2}, {12, 22}}}, {add, rect(1, 8.6, 13, 15.4)}};
        i["swap"] = {{add, {{0, 12}, {8.4, 3}, {8.4, 21}}}, {add, {{24, 12}, {15.6, 3}, {15.6, 21}}},
                     {add, rect(7, 9, 17, 15)}};
        i["remove"] = {{add, bar(4, 4, 20, 20, 5.4)}, {add, bar(20, 4, 4, 20, 5.4)}};
        return i;
    }();
    return all;
}

using Dots = std::vector<std::vector<int>>;      // how solid each pixel is, 0 to 255

// The first dot with its middle at x or past it. Dividing can be out by a hair.
int first_past(double x, double step)
{
    int dot = std::max(0, int(x / step) - 1);
    while ((dot + 0.5) * step < x)
        ++dot;
    return dot;
}

Dots icon_dots(const QString &name, int size)
{
    constexpr int fine = 4;
    const int n = size * fine;
    const double step = 24.0 / n;
    Dots spots(n, std::vector<int>(n)), out(size, std::vector<int>(size));
    for (const Piece &piece : icons()[name]) {
        double top = 24, bottom = 0;
        for (const QPointF &p : piece.shape) {
            top = std::min(top, p.y());
            bottom = std::max(bottom, p.y());
        }
        for (int j = std::max(0, int(top / step)); j < std::min(n, int(bottom / step) + 1); ++j) {
            const double y = (j + 0.5) * step;
            std::vector<double> cuts;            // where this row crosses the edges
            for (int k = 0; k < piece.shape.size(); ++k) {
                const QPointF a = piece.shape[k], b = piece.shape[(k + 1) % piece.shape.size()];
                if ((a.y() > y) != (b.y() > y))
                    cuts.push_back((b.x() - a.x()) * (y - a.y()) / (b.y() - a.y()) + a.x());
            }
            std::sort(cuts.begin(), cuts.end());
            for (size_t k = 0; k + 1 < cuts.size(); k += 2)
                for (int i = first_past(cuts[k], step); i < std::min(n, first_past(cuts[k + 1], step)); ++i)
                    spots[j][i] = piece.adds;
        }
    }
    for (int y = 0; y < n; ++y)
        for (int x = 0; x < n; ++x)
            out[y / fine][x / fine] += spots[y][x];
    for (auto &row : out)
        for (int &dot : row)
            dot = 255 * dot / (fine * fine);
    return out;
}

QImage white(const Dots &dots)
{
    QImage image(int(dots[0].size()), int(dots.size()), QImage::Format_ARGB32);
    for (int y = 0; y < image.height(); ++y)
        for (int x = 0; x < image.width(); ++x)
            image.setPixel(x, y, qRgba(255, 255, 255, dots[y][x]));
    return image;
}
} // namespace

QImage icon_image(const QString &name, int size) { return white(icon_dots(name, size)); }

QImage label_image(const QString &words, int scale, const QString &icon, int size)
{
    Dots rows(8 * scale, std::vector<int>(words.size() * 8 * scale));
    int from = int(rows[0].size()), to = 0;
    for (int c = 0; c < words.size(); ++c) {
        const auto shape = glyph(std::string(1, char(words[c].unicode())));
        for (int y = 0; y < 8 * scale; ++y)
            for (int x = 0; x < 8 * scale; ++x)
                if (shape[y / scale] >> (7 - x / scale) & 1) {
                    const int at = c * 8 * scale + x;
                    rows[y][at] = 255;
                    from = std::min(from, at);
                    to = std::max(to, at + 1);
                }
    }
    for (auto &row : rows)
        row = std::vector<int>(row.begin() + from, row.begin() + to);
    if (icon.isEmpty())
        return white(rows);
    const Dots picture = icon_dots(icon, size);
    const int high = std::max(size, int(rows.size())) + 6 * scale, gap = std::max(4, size / 3);      // with some space
    Dots both(high, std::vector<int>(size + gap + rows[0].size()));
    const int a = (high - size) / 2, b = (high - int(rows.size())) / 2;
    for (int y = 0; y < size; ++y)
        std::copy(picture[y].begin(), picture[y].end(), both[a + y].begin());
    for (size_t y = 0; y < rows.size(); ++y)
        std::copy(rows[y].begin(), rows[y].end(), both[b + y].begin() + size + gap);
    return white(both);
}

QImage speccy(const QString &words, int across, int down)
{
    QImage image(int(words.size()) * 8 * across, 8 * down, QImage::Format_RGB32);
    for (int x = 0; x < image.width(); ++x) {
        const auto shape = glyph(std::string(1, char(words[x / across / 8].unicode())));
        for (int y = 0; y < image.height(); ++y)
            image.setPixel(x, y, shape[y / down] >> (7 - x / across % 8) & 1 ? rgb(10) : BG.rgb());
    }
    return image;
}

// How much of each pixel in a square this size is in each eighth of the square
static const std::vector<std::array<double, 8>> &shares(int size)
{
    static QMap<int, std::vector<std::array<double, 8>>> kept;
    auto &all = kept[size];
    if (all.empty())
        for (int x = 0; x < size; ++x) {
            std::array<double, 8> part;
            for (int n = 0; n < 8; ++n)
                part[n] = std::max(0., std::min(x + 1., (n + 1) * size / 8.) - std::max(double(x), n * size / 8.));
            all.push_back(part);
        }
    return all;
}

void draw_glyph(QImage &image, int left, int top, const std::string &square, int size, QRgb fore, QRgb back)
{
    const auto shape = glyph(square);
    const auto &part = shares(size);
    std::vector<std::array<double, 8>> lines(size);          // by column, then row of the character
    for (int x = 0; x < size; ++x)
        for (int row = 0; row < 8; ++row) {
            lines[x][row] = 0;
            for (int n = 0; n < 8; ++n)
                if (shape[row] >> (7 - n) & 1)
                    lines[x][row] += part[x][n];
        }
    for (int y = 0; y < size; ++y) {
        QRgb *out = reinterpret_cast<QRgb *>(image.scanLine(top + y)) + left;
        for (int x = 0; x < size; ++x) {
            double lit = 0;
            for (int row = 0; row < 8; ++row)
                if (part[y][row])
                    lit += part[y][row] * lines[x][row];
            lit = std::min(1., lit);
            auto mix = [&](int f, int b) { return lit == 0 ? b : lit == 1 ? f : even_round(b + (f - b) * lit); };
            out[x] = qRgb(mix(qRed(fore), qRed(back)), mix(qGreen(fore), qGreen(back)), mix(qBlue(fore), qBlue(back)));
        }
    }
}

QImage render_small(const Attrs &attrs, Layer layer, bool ghost, const Text &text)
{
    const auto rows = pixel_rows(attrs, layer, text);
    QImage image(COLS * 8, ROWS * 8, QImage::Format_RGB32);
    for (int y = 0; y < image.height(); ++y) {
        QRgb *out = reinterpret_cast<QRgb *>(image.scanLine(y));
        for (int x = 0; x < image.width(); ++x) {
            const int i = y / 8 * COLS + x / 8;
            const bool dot = ghost && y % 8 / 3 == 1 && y % 8 < 5 && (x % 8 == 3 || x % 8 == 4) && text[i].empty();
            out[x] = rgb(dot ? layer_colour(attrs[i], other(layer)) : rows[y][x]);
        }
    }
    return image;
}

QImage enlarged(const QImage &image, int times) { return image.scaled(image.size() * times); }

void IconSet::resize(int to)
{
    if (to == size)
        return;
    size = to;
    for (auto i = icons().begin(); i != icons().end(); ++i)
        images[i.key()] = icon_image(i.key(), size);
}

void LabelSet::resize(int to, int icon_size)
{
    if (to == scale && icon_size == icons)
        return;
    scale = to;
    icons = icon_size;
    for (auto i = images.begin(); i != images.end(); ++i)
        *i = label_image(i.key().first, scale, i.key().second, icons);
}

const QImage *LabelSet::get(const QString &words, const QString &icon)
{
    const auto key = qMakePair(words, icon);
    if (!images.contains(key))
        images[key] = label_image(words, scale, icon, icons);
    return &images[key];
}

// ---------------------------------------------------------------- boxes

Box::Box(QWidget *parent, Kind k, const QFont *font, const QString &t)
    : QWidget(parent), kind(k), face(font), border(k == Label || k == Tick || k == Dot ? 2 : 0),
      ring(k == Label || k == Plain ? 0 : 1), words(t)
{
    setSizePolicy(QSizePolicy::Preferred, QSizePolicy::Preferred);
    connect(&timer, &QTimer::timeout, this, [this] {
        timer.setInterval(repeat);
        if (down && over && clicked)
            clicked();
    });
}

void Box::set_text(const QString &t)
{
    if (t != words) {
        words = t;
        updateGeometry();
        update();
    }
}

void Box::set_image(const QImage *i) { image = i; updateGeometry(); update(); }
void Box::set_back(const QColor &c) { if (c != back) { back = c; update(); } }
void Box::set_fore(const QColor &c) { if (c != fore) { fore = c; update(); } }
void Box::set_edge(const QColor &c) { if (c != edge) { edge = c; update(); } }
void Box::set_on(bool b) { if (b != on) { on = b; update(); } }

// Windows measures its dialogs in quarters of an average letter across, and eighths of a line down
static int across(const QFont &font, int units)
{
    static const QString letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz";
    return (units * ((width_of(font, letters) + 26) / 52) + 2) / 4;
}

static int down_by(const QFont &font, int units) { return (units * line_of(font).height + 4) / 8; }

// Worked out by measuring Tk's own widgets on Windows
QSize Box::sizeHint() const
{
    if (kind == Plain)
        return QWidget::sizeHint();
    const int inset = 2 * (ring + border);
    const bool flat = kind == Toggle, mark = kind == Tick || kind == Dot;
    int w = 0, h = 0;
    if (image && words.isEmpty()) {
        w = wide ? wide : image->width();
        h = high ? high : image->height();
        const int more = flat && !wide ? 2 : 0;
        return {w + inset + more + (flat && wide ? 2 : 0), h + inset + more + (flat && high ? 2 : 0)};
    }
    const int line = line_of(*face).height, more = down_by(*face, 10) - 2 - line;
    w = wide ? wide * width_of(*face, "0") : width_of(*face, words);
    h = (high ? high : 1 + int(words.count('\n'))) * line;
    if (image) {
        w += image->width() + padx;
        h = std::max(h, image->height());
    }
    if (mark) {
        w += 13 + across(*face, 3) + 2;
        h = std::max(h + std::max(more, image ? 2 : 1) + 2 * pady, 15) - 2 * pady;
    } else if (kind == Button) {
        w += wide ? 2 : across(*face, 6) - 8;
        h += down_by(*face, 14) - 8 - line;
    } else if (flat) {
        w += 2;
        h += std::max(more, image ? 2 : 1);
    }
    return {w + inset + 2 * padx, h + inset + 2 * pady};
}

void Box::paintEvent(QPaintEvent *)
{
    QPainter p(this);
    const bool lit = down && over && isEnabled() && kind != Label && kind != Plain;
    const QColor inside = (kind == Toggle && on) ? chosen : lit && (kind == Button || kind == Toggle) ? PRESSED : back;
    if (kind == Label && ring) {
        p.fillRect(rect(), edge);
        p.fillRect(rect().adjusted(ring, ring, -ring, -ring), inside);
    } else {
        p.fillRect(rect(), inside);
    }
    if (chief) {
        p.setPen(QColor(0x9e, 0x9e, 0x9e));
        p.drawRect(rect().adjusted(0, 0, -1, -1));
    }
    if (ready)                                   // dots round the inside
        for (int y = 2; y < height() - 2; ++y)
            for (int x = 2; x < width() - 2; ++x)
                if ((x == 2 || y == 2 || x == width() - 3 || y == height() - 3) && (x + y) % 2)
                    p.fillRect(x, y, 1, 1, Qt::white);
    if (kind == Plain)
        return;
    const int lines = 1 + int(words.count('\n'));
    const QFont &letters = face ? *face : font();
    const Line size = line_of(letters);
    int tw = 0;
    for (const QString &line : words.split('\n'))
        tw = std::max(tw, width_of(letters, line));
    const int th = words.isEmpty() ? 0 : lines * size.height;
    const int iw = image ? image->width() : 0, ih = image ? image->height() : 0;
    const int w = iw + tw + (image && tw ? padx : 0), h = std::max(ih, th);
    const int inset = ring + border;
    const int mark = kind == Tick || kind == Dot ? 13 + across(*face, 3) + 1 : 0;
    const bool bare = image && words.isEmpty();
    const int px = bare ? 0 : padx, py = bare ? 0 : pady;
    int x = anchor & Qt::AlignLeft ? inset + px : (width() - mark - w) / 2;
    int y = anchor & Qt::AlignTop ? inset + py : (height() - h) / 2;
    x += mark + (kind == Toggle && anchor & Qt::AlignLeft ? 1 : 0);
    if ((kind == Toggle && on) || (kind == Button && lit)) {
        ++x;
        ++y;
    }
    if (image)
        p.drawImage(x, y + (h - ih) / 2, *image);
    if (!words.isEmpty()) {
        p.setPen(isEnabled() ? fore : faded);
        int line = y + (h - th) / 2 + size.ascent;
        const int tx = x + (image ? iw + padx : 0);
        for (const QString &l : words.split('\n')) {
            write(p, letters, tx, line, l);
            line += size.height;
        }
    }
    if (!mark)
        return;
    const int bx = anchor & Qt::AlignLeft ? inset + 2 : (width() - mark - w) / 2 + 1, by = (height() - 13) / 2;
    const QColor dark(0x68, 0x68, 0x68), pale(0xa0, 0xa0, 0xa0), black(0, 0, 0);
    const QColor tick = isEnabled() ? fore : faded;
    p.translate(bx, by);
    if (kind == Tick) {
        p.fillRect(0, 0, 13, 13, pale);
        p.fillRect(0, 0, 12, 1, dark);
        p.fillRect(0, 0, 1, 12, dark);
        p.fillRect(1, 1, 11, 11, back);
        p.fillRect(1, 1, 10, 1, black);
        p.fillRect(1, 1, 1, 10, black);
        if (on)
            for (int i = 0; i < 7; ++i)
                p.fillRect(3 + i, 5 + (i < 2 ? i : 4 - i) , 1, 3, tick);
    } else {
        static const char *ring_map[13] = {"....dddd.....", "..ddkkkkdd...", ".dkk    kkp..", ".dk      kp..",
                                           "dk        kp.", "dk        kp.", "dk        kp.", "dk        kp.",
                                           ".dk      kp..", ".dkk    kkp..", "..ppkkkkpp...", "....pppp.....", "............."};
        for (int r = 0; r < 13; ++r)
            for (int c = 0; c < 13; ++c)
                if (const char k = ring_map[r][c]; k != '.' && k != ' ')
                    p.fillRect(c, r, 1, 1, k == 'd' ? dark : k == 'p' ? pale : black);
        if (on) {
            p.fillRect(4, 5, 4, 2, tick);
            p.fillRect(5, 4, 2, 4, tick);
        }
    }
}

void Box::mousePressEvent(QMouseEvent *e)
{
    if (!isEnabled())
        return;
    if (pressed)
        pressed(e);
    if (e->button() == Qt::LeftButton && kind != Label && kind != Plain) {
        down = over = true;
        update();
        if (repeat && clicked) {
            clicked();
            timer.start(300);
        }
    } else if (kind == Label || kind == Plain) {
        e->setAccepted(bool(pressed));
    }
}

void Box::mouseReleaseEvent(QMouseEvent *e)
{
    if (e->button() != Qt::LeftButton || !down)
        return;
    down = false;
    timer.stop();
    update();
    if (over && !repeat && clicked && isEnabled())
        clicked();
}

void Box::mouseMoveEvent(QMouseEvent *e)
{
    if (down && over != rect().contains(e->position().toPoint())) {
        over = !over;
        update();
    }
}

void Box::mouseDoubleClickEvent(QMouseEvent *e)
{
    if (doubled && e->button() == Qt::LeftButton)
        doubled(e);
    else
        mousePressEvent(e);
}

void Box::enterEvent(QEnterEvent *) { if (entered) entered(); }
void Box::leaveEvent(QEvent *) { if (left) left(); }

// ---------------------------------------------------------------- entries

Entry::Entry(QWidget *parent, const QFont *font, int c, const QColor &b, const QColor &f, int r)
    : QLineEdit(parent), face(font), chars(c), ring(r), back(b), fore(f)
{
    setFrame(false);
    setContextMenuPolicy(Qt::NoContextMenu);
    set_back(b);
}

void Entry::set_back(const QColor &c)
{
    back = c;
    QPalette p = palette();
    p.setColor(QPalette::Base, back);
    p.setColor(QPalette::Text, fore);
    p.setColor(QPalette::Disabled, QPalette::Base, BG);
    p.setColor(QPalette::Disabled, QPalette::Text, FADED);
    chosen_colours(p);
    setPalette(p);
    setFont(*face);
    setTextMargins(ring + 1 - 2, 0, ring + 1 - 2, 0);        // Qt has 2 pixels of its own
}

QSize Entry::sizeHint() const
{
    return {chars * width_of(*face, "0") + 2 * ring + 2, line_of(*face).height + 2 * ring + 2 + 2 * above};
}

void Entry::focusInEvent(QFocusEvent *e)
{
    QLineEdit::focusInEvent(e);
    if (focused)
        focused();
}

void Entry::focusOutEvent(QFocusEvent *e)
{
    QLineEdit::focusOutEvent(e);
    if (left)
        left();
}

void Entry::paintEvent(QPaintEvent *e)
{
    QLineEdit::paintEvent(e);
    if (!sunk)
        return;
    QPainter p(this);
    p.fillRect(0, 0, width() - 1, 1, QColor(0xa6, 0xa6, 0xa6));
    p.fillRect(0, 0, 1, height() - 1, QColor(0xa6, 0xa6, 0xa6));
}

Spin::Spin(QWidget *parent, const QFont *font) : QWidget(parent), box(new Entry(this, font, 4))
{
    box->installEventFilter(this);
    connect(&timer, &QTimer::timeout, this, [this] {
        timer.setInterval(100);
        step(held);
    });
}

QSize Spin::sizeHint() const { return box->sizeHint() + QSize(12, 0); }
void Spin::resizeEvent(QResizeEvent *) { box->setGeometry(0, 0, width() - 12, height()); }

void Spin::step(int by)
{
    bool ok;
    double v = box->text().replace(',', '.').toDouble(&ok);
    v = ok ? v + by * 0.1 : LEAST_PILOT;
    box->setText(QString::number(std::min(std::max(v, LEAST_PILOT), MOST_PILOT), 'f', 1));
}

// A raised edge, as on Tk's classic buttons
static void raised(QPainter &p, const QRect &r, const QColor &face)
{
    const QColor light(std::min(255, face.red() * 14 / 10), std::min(255, face.green() * 14 / 10), std::min(255, face.blue() * 14 / 10));
    p.fillRect(r, face);
    p.fillRect(r.x(), r.y(), r.width(), 1, light);
    p.fillRect(r.x(), r.y(), 1, r.height(), light);
    p.fillRect(r.x(), r.bottom(), r.width(), 1, face.darker(167));
    p.fillRect(r.right(), r.y(), 1, r.height(), face.darker(167));
}

void Spin::paintEvent(QPaintEvent *)
{
    QPainter p(this);
    p.fillRect(rect(), isEnabled() ? DARK : BG);
    const int x = width() - 12, half = (height() - 1) / 2;
    for (int n = 0; n < 2; ++n) {
        const QRect r(x, n ? half : 1, 11, half - 1 + n * (height() % 2));
        raised(p, r, BUTTON);
        const int my = r.center().y();
        for (int i = 0; i < 3; ++i)
            p.fillRect(r.center().x() - i, n ? my + 1 - i : my - 1 + i, 2 * i + 1, 1, isEnabled() ? QColor(Qt::white) : FADED);
    }
}

void Spin::mousePressEvent(QMouseEvent *e)
{
    if (e->button() != Qt::LeftButton || !isEnabled())
        return;
    held = e->position().y() < height() / 2 ? 1 : -1;
    step(held);
    timer.start(400);
}

void Spin::mouseReleaseEvent(QMouseEvent *) { timer.stop(); }

bool Spin::eventFilter(QObject *, QEvent *e)
{
    if (e->type() != QEvent::KeyPress)
        return false;
    const int key = static_cast<QKeyEvent *>(e)->key();
    if (key != Qt::Key_Up && key != Qt::Key_Down)
        return false;
    step(key == Qt::Key_Up ? 1 : -1);
    return true;
}

// ---------------------------------------------------------------- the slider

constexpr int BLOCK = 30;

Slider::Slider(QWidget *parent) : QWidget(parent)
{
    connect(&timer, &QTimer::timeout, this, [this] {
        timer.setInterval(100);
        step();
    });
}

void Slider::set(int v, int l)
{
    value = v;
    last = l;
    setEnabled(last > 0);
    update();
}

int Slider::block_at() const { return last ? int(double(value) * (width() - BLOCK) / last + 0.5) : 0; }

void Slider::paintEvent(QPaintEvent *)
{
    QPainter p(this);
    p.fillRect(rect(), DARK);
    const int x = block_at();
    const int h = height(), half = BLOCK / 2;
    const QColor light((BUTTON.red() + 256) / 2, (BUTTON.green() + 256) / 2, (BUTTON.blue() + 256) / 2);
    p.fillRect(x, 0, BLOCK, h, Qt::black);
    p.fillRect(x, 0, BLOCK - 1, 1, light);
    p.fillRect(x, 0, half - 1, h - 2, light);
    p.fillRect(x, 0, 1, h - 1, light);
    p.fillRect(x + half, 0, half - 2, h - 2, light);
    p.fillRect(x + 2, 2, half - 3, h - 4, BUTTON);
    p.fillRect(x + half + 1, 2, half - 3, h - 4, BUTTON);
}

void Slider::step()
{
    const int to = std::min(std::max(value + going, 0), last);
    if (to != value && moved)
        moved(to);
}

void Slider::mousePressEvent(QMouseEvent *e)
{
    if (e->button() != Qt::LeftButton)
        return;
    const int x = int(e->position().x()), block = block_at();
    if (x >= block && x < block + BLOCK) {
        grabbed = x - block;
    } else {
        going = x < block ? -1 : 1;
        step();
        timer.start(300);
    }
}

void Slider::mouseMoveEvent(QMouseEvent *e)
{
    if (grabbed < 0)
        return;
    const int space = std::max(1, width() - BLOCK), x = std::min(std::max(int(e->position().x()) - grabbed, 0), space);
    const int to = int(double(x) * last / space + 0.5);
    if (to != value && moved)
        moved(to);
}

void Slider::mouseReleaseEvent(QMouseEvent *)
{
    grabbed = -1;
    timer.stop();
}

// ---------------------------------------------------------------- groups

Group::Group(QWidget *parent, const QFont *font, const QString &t) : QWidget(parent), face(font), title(t)
{
    auto *inside = new QVBoxLayout(this);
    inside->setSpacing(0);
    inside->setContentsMargins(9, line_of(*font).height + 2 + 6, 9, 7);
}

void Group::paintEvent(QPaintEvent *)
{
    QPainter p(this);
    const Line size = line_of(*face);
    const int line = (size.height + 2) / 2;
    p.fillRect(rect(), BG);
    p.setPen(Qt::black);
    p.drawRect(0, line, width() - 1, height() - 1 - line);
    p.fillRect(5, 0, width_of(*face, title) + 2, size.height + 2, BG);
    p.setPen(FG);
    write(p, *face, 6, 1 + size.ascent, title);
}
