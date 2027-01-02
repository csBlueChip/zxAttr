// A picture on the screen, and what can be cut from it.
#include "app.h"
#include <QMouseEvent>
#include <QPainter>
#include <cmath>

Clip::Clip(const Screen &s, const Cells &from, const QList<Layer> &l, bool with_text)
    : layers(l), border(s.picture.border), words(with_text)
{
    int x0 = COLS, y0 = ROWS, x1 = 0, y1 = 0;
    for (QPoint p : from) {
        x0 = std::min(x0, p.x());
        y0 = std::min(y0, p.y());
        x1 = std::max(x1, p.x());
        y1 = std::max(y1, p.y());
    }
    w = x1 - x0 + 1;
    h = y1 - y0 + 1;
    for (QPoint p : from) {
        cells[{p.y() - y0, p.x() - x0}] = s.picture.attrs[at(p)];
        if (words)
            text[{p.y() - y0, p.x() - x0}] = s.picture.text[at(p)];
    }
}

// Where each part of it is, leaving out any part that hasn't moved
Cells Piece::outline() const
{
    QList<QPoint> moved;
    if (!lifted || at != home)
        moved << at;
    if (clip.words && (!lifted || words_at != home))
        moved << words_at;
    if (moved.isEmpty())
        moved << home;
    Cells out;
    for (QPoint p : moved)
        for (auto c = clip.cells.begin(); c != clip.cells.end(); ++c)
            out << p + QPoint(c.key().second, c.key().first);
    return out;
}

Screen::Screen(QWidget *parent, App *a, bool g) : QWidget(parent), ghost(g), grid(g), app(a), looks(SIZE)
{
    document = std::make_shared<Document>(Document{picture, ""});
    setCursor(Qt::CrossCursor);
    setMouseTracking(true);
    setAttribute(Qt::WA_OpaquePaintEvent);
}

// Undo puts the same document back, so it still knows where it was last saved.
void Screen::put(const Loaded &l)
{
    picture = l.picture;
    picture.text = respaced(picture.text);
    document = l.document ? l.document : std::make_shared<Document>(Document{picture, ""});
}

Loaded Screen::copy() const { return {picture, std::make_shared<Document>(*document)}; }

QList<Layer> Screen::layers() const
{
    return view == SHOW_FLASH ? QList<Layer>{PAPER, INK} : QList<Layer>{Layer(view)};
}

QPoint Screen::cell_at(QPoint p) const
{
    auto div = [this](int n) { return n >= 0 ? n / cell : -((-n + cell - 1) / cell); };
    return {div(p.x() - left), div(p.y() - top)};
}

void Screen::place(const QRect &where, int size)
{
    setGeometry(where);
    const int l = int(std::floor((where.width() - COLS * size) / 2.0)), t = int(std::floor((where.height() - ROWS * size) / 2.0));
    if (size == cell && l == left && t == top)
        return;
    left = l;
    top = t;
    if (size != cell) {
        cell = size;
        image = QImage(COLS * cell + grid, ROWS * cell + grid, QImage::Format_RGB32);
        looks.assign(SIZE, Look());
    }
    show_cross({});
    update();
}

void Screen::draw(const Attrs &attrs, const Text &shown_text, Layer phase)
{
    if (!cell)                                   // it has no size yet
        return;
    const bool flashing = view == SHOW_FLASH;
    const Layer layer = flashing ? phase : Layer(view);
    const Text text = words ? respaced(shown_text) : no_text();
    const bool dots = ghosts();
    // the grid needs one more line on the right and at the bottom. It can't be left out of the image
    // while it flashes, so it hides in the border
    const QRgb end = flashing ? rgb(picture.border) : GRID.rgb();
    if (grid && closing != end)
        looks.assign(SIZE, Look());
    closing = end;
    for (int i = 0; i < SIZE; ++i) {
        const int a = attrs[i];
        Look look;
        look.main = layer_colour(a, layer);
        look.lined = grid && !flashing;
        const int under = layer_colour(a, other(layer));
        // bright black is the same as black
        if (!text[i].empty()) {
            look.letter = text[i];
            look.fore = under;
            if ((a & 7) == (a >> 3 & 7) || text[i] == " ") {         // solid, or a keyword's space: grey
                const QRgb back = rgb(look.main);
                look.fore = qRed(back) + qGreen(back) + qBlue(back) < 300 ? 16 : 17;
                if (flashing)
                    look.letter.clear();
                else if (text[i] == " ")
                    look.letter = std::string(1, SPACE_MARK);
            }
        } else if (dots && rgb(under) != rgb(look.main)) {
            look.dot = under;
        }
        if (!(look == looks[i])) {
            looks[i] = look;
            draw_square(i);
        }
    }
}

void Screen::draw_square(int i)
{
    const Look &look = looks[i];
    const int col = i % COLS, line = i / COLS, x = col * cell, y = line * cell, inset = look.lined;
    const QRgb main = rgb(look.main), edge = look.lined ? GRID.rgb() : main;
    auto fill = [&](int fx, int fy, int w, int h, QRgb c) {
        for (int r = fy; r < fy + h; ++r) {
            QRgb *out = reinterpret_cast<QRgb *>(image.scanLine(r));
            std::fill(out + fx, out + fx + w, c);
        }
    };
    if (grid) {                                  // the lines on its top and left, and round the outside
        fill(x, y, cell + (col == COLS - 1), 1, edge);
        fill(x, y, 1, cell + (line == ROWS - 1), edge);
        if (col == COLS - 1)
            fill(x + cell, y, 1, cell + (line == ROWS - 1), *closing);
        if (line == ROWS - 1)
            fill(x, y + cell, cell + (col == COLS - 1), 1, *closing);
    }
    const int size = cell - inset;
    if (!look.letter.empty()) {
        const QRgb fore = look.fore == 16 ? qRgb(112, 112, 120) : look.fore == 17 ? qRgb(150, 150, 158) : rgb(look.fore);
        draw_glyph(image, x + inset, y + inset, look.letter, size, fore, main);
    } else {
        fill(x + inset, y + inset, size, size, main);
        if (look.dot >= 0) {
            const int gap = even_round(cell * 0.35), count = cell - 2 * gap + 1;
            fill(x + gap, y + gap, count, count, rgb(look.dot));
        }
    }
    update(left + x, top + y, cell + 1, cell + 1);
}

void Screen::outline(const Cells &cells)
{
    if (cells != outlined) {
        outlined = cells;
        update();
    }
}

void Screen::show_cross(std::optional<QPoint> to)
{
    if (view == SHOW_FLASH || (to && !on_screen(*to)))
        to.reset();
    if (to != cross_at) {
        cross_at = to;
        update();
    }
}

void Screen::rubber(const QRect *r)
{
    band = r ? std::optional(*r) : std::nullopt;
    update();
}

// How bright a colour looks, 0 to 1 (the WCAG formula)
static double luminance(QRgb c)
{
    auto part = [](int v) { const double x = v / 255.0; return x <= 0.04045 ? x / 12.92 : std::pow((x + 0.055) / 1.055, 2.4); };
    return 0.2126 * part(qRed(c)) + 0.7152 * part(qGreen(c)) + 0.0722 * part(qBlue(c));
}

// The crosshair's colour and thickness, 1 to 3, for the line between two cells of these colours
static std::pair<QColor, int> cross_look(QRgb a, QRgb b)
{
    const double one = luminance(a), two = luminance(b), dark = std::min(one, two), light = std::max(one, two);
    if (light == 0)
        return {QColor(0x7c, 0x7c, 0x84), 1};    // black: a little brighter than the grid
    if (light < 0.4)
        return {QColor(0xc8, 0xc8, 0xc8), 2};    // blue, red and magenta
    if (dark == 0)
        return {QColor(0x70, 0x70, 0x70), 2};    // has to show against both sides
    return {QColor(0, 0, 0), 3};                 // green to white: thicker, as the grid is dark too
}

// The edges of a shape as straight lines, in cell units
static QList<QLine> outline_of(const Cells &cells)
{
    QMap<std::pair<int, int>, bool> across, down;            // shared edges cancel out. By line, then along it
    auto flip = [](auto &m, int a, int b) { if (!m.remove({a, b})) m[{a, b}] = true; };
    for (QPoint p : cells) {
        flip(across, p.y(), p.x());
        flip(across, p.y() + 1, p.x());
        flip(down, p.x(), p.y());
        flip(down, p.x() + 1, p.y());
    }
    QList<QLine> lines;
    for (bool level : {true, false}) {
        const auto &m = level ? across : down;
        for (auto i = m.begin(); i != m.end(); ++i) {
            const auto [line, from] = i.key();
            if (m.contains({line, from - 1}))
                continue;
            int to = from + 1;
            while (m.contains({line, to}))
                ++to;
            lines << (level ? QLine(from, line, to, line) : QLine(line, from, line, to));
        }
    }
    return lines;
}

// A level or upright line, with square ends that stick out by half its thickness
static QRect thick(const QLine &l, int t, bool ends = true)
{
    const int out = ends ? t / 2 : 0;
    if (l.y1() == l.y2())
        return {l.x1() - out, l.y1() - t / 2, l.x2() - l.x1() + 2 * out, t};
    return {l.x1() - t / 2, l.y1() - out, t, l.y2() - l.y1() + 2 * out};
}

void Screen::paintEvent(QPaintEvent *)
{
    QPainter p(this);
    const QColor outside = grid ? colour(app->screen->picture.border) : QColor(Qt::black);
    if (image.isNull()) {
        p.fillRect(rect(), outside);
        return;
    }
    const QRect inside(left, top, image.width(), image.height());
    p.setClipRegion(QRegion(rect()) - inside);
    p.fillRect(rect(), outside);
    p.setClipping(false);
    p.drawImage(left, top, image);
    auto real = [this](const QLine &l) {
        return QLine(left + l.x1() * cell, top + l.y1() * cell, left + l.x2() * cell, top + l.y2() * cell); };

    if (squared) {
        for (int x = 0; x <= COLS; ++x)
            p.fillRect(left + std::min(x * cell, width() - 1), top, 1, ROWS * cell, GRID);
        for (int y = 0; y <= ROWS; ++y)
            p.fillRect(left, top + std::min(y * cell, height() - 1), COLS * cell, 1, GRID);
    }
    // light the grid lines either side of the mouse's column and row, in pieces one cell long so
    // that each can suit the colours next to it
    if (cross_at) {
        const QRgb round = rgb(picture.border);
        auto seen = [&](int x, int y) { return on_screen({x, y}) ? rgb(looks[at({x, y})].main) : round; };
        auto piece = [&](const QLine &l, QRgb a, QRgb b) {
            const auto [c, t] = cross_look(a, b);
            // a clipboard's squares are too small for thick ones
            const int wide = t == 1 || !grid ? 1 : std::max(t, cell * t / 20);
            const QLine r = real(l);
            const int x = width() - 1, y = height() - 1;
            p.fillRect(thick({std::min(r.x1(), x), std::min(r.y1(), y), std::min(r.x2(), x), std::min(r.y2(), y)}, wide), c);
        };
        for (int x : {cross_at->x(), cross_at->x() + 1})
            for (int y = 0; y < ROWS; ++y)
                piece({x, y, x, y + 1}, seen(x - 1, y), seen(x, y));
        for (int y : {cross_at->y(), cross_at->y() + 1})
            for (int x = 0; x < COLS; ++x)
                piece({x, y, x + 1, y}, seen(x, y - 1), seen(x, y));
    }
    if (band) {
        p.setPen(Qt::white);
        p.drawRect(band->normalized().adjusted(0, 0, -1, -1));
    }
    if (!outlined.isEmpty()) {                   // dashes, over black
        const QList<QLine> edges = outline_of(outlined);
        for (const QLine &l : edges)
            p.fillRect(thick(real(l), grid ? 4 : 3), Qt::black);
        const int t = grid ? 2 : 1, dash = grid ? 2 : 3;           // as Windows draws them
        for (const QLine &l : edges) {
            const QLine r = real(l);
            const int length = std::max(r.dx(), r.dy());
            for (int from = 0; from < length; from += 2 * dash) {
                const int to = std::min(from + dash, length);
                const QPoint unit = r.dx() ? QPoint(1, 0) : QPoint(0, 1);
                p.fillRect(thick(QLine(r.p1() + unit * from, r.p1() + unit * to), t, false), Qt::white);
            }
        }
    }
}

static Mouse mouse(const QMouseEvent *e, bool right)
{
    return {e->position().toPoint(), right ? 3 : 1, e->modifiers().testFlag(Qt::ShiftModifier),
            e->modifiers().testFlag(Qt::ControlModifier)};
}

void Screen::mousePressEvent(QMouseEvent *e)
{
    if (e->button() == Qt::LeftButton || e->button() == Qt::RightButton)
        app->press(this, mouse(e, e->button() == Qt::RightButton));
}

void Screen::mouseDoubleClickEvent(QMouseEvent *e)
{
    const bool left_button = e->button() == Qt::LeftButton, shift = e->modifiers().testFlag(Qt::ShiftModifier);
    if (left_button || e->button() == Qt::RightButton)
        app->press(this, mouse(e, !left_button), left_button && shift, left_button && !shift);
}

void Screen::mouseReleaseEvent(QMouseEvent *e)
{
    if (e->button() == Qt::LeftButton || e->button() == Qt::RightButton)
        app->release(mouse(e, e->button() == Qt::RightButton));
}

void Screen::mouseMoveEvent(QMouseEvent *e)
{
    if (e->buttons() & (Qt::LeftButton | Qt::RightButton))
        app->move_on(this, mouse(e, !(e->buttons() & Qt::LeftButton)));
    else if (!e->buttons())
        app->hover(this, mouse(e, false));
}

void Screen::leaveEvent(QEvent *) { show_cross({}); }
