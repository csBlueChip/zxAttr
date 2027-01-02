// The look of zxattr: icons, the Spectrum's font, and plain widgets that are laid out and drawn as
// Tk's are on Windows, so that this looks the same as the Python version.
#pragma once
#include "zx.h"
#include <QFont>
#include <QImage>
#include <QLineEdit>
#include <QTimer>
#include <QWidget>
#include <functional>

inline const QColor BG(0x26, 0x26, 0x2b), FG(0xe8, 0xe8, 0xea), GRID(0x3a, 0x3a, 0x40), BUTTON(0x3a, 0x3a, 0x42),
    BLUE(0x2f, 0x6f, 0xd0), GREEN(0x23, 0x8a, 0x43), ACCENT(0xff, 0x9d, 0x2e), WARN(0xff, 0x5a, 0x4d),
    DARK(0x18, 0x18, 0x1b), GREY(0x9a, 0x9a, 0xa2), PRESSED(0x4a, 0x4a, 0x54), FADED(0x77, 0x77, 0x7f),
    RED(0xc0, 0x20, 0x20), YELLOW(0xff, 0xff, 0);

int even_round(double);                          // halves go to the even number, as in Python
inline QColor colour(int index) { return QColor::fromRgb(rgb(index)); }
QImage icon_image(const QString &name, int size);
// Words in the Spectrum's font, after an icon if there is one, with nothing blank either side
QImage label_image(const QString &words, int scale, const QString &icon = "", int size = 0);
// A line in the same font and its BRIGHT red. across and down are how big to make each dot
QImage speccy(const QString &words, int across, int down);
// A character at any size, with the edges smoothed when it isn't a multiple of 8 pixels
void draw_glyph(QImage &, int x, int y, const std::string &square, int size, QRgb fore, QRgb back);
// A picture as 256 x 192, with dots of the other layer if ghost
QImage render_small(const Attrs &, Layer, bool ghost, const Text &);
QImage enlarged(const QImage &, int times);

// Every icon at one size. Changing the size changes them wherever they are shown.
class IconSet {
public:
    int size = 0;
    void resize(int);
    const QImage *operator[](const QString &name) { return &images[name]; }
private:
    QMap<QString, QImage> images;
};

// The same for labels in the Spectrum's font.
class LabelSet {
public:
    void resize(int scale, int icons = 0);
    const QImage *get(const QString &words, const QString &icon = "");
private:
    QMap<QPair<QString, QString>, QImage> images;
    int scale = 1, icons = 15;
};

// Plain is a box for other widgets. Label, Button, Toggle (a button that stays down), Tick and Dot.
class Box : public QWidget {
public:
    enum Kind { Plain, Label, Button, Toggle, Tick, Dot };
    using Mouse = std::function<void(QMouseEvent *)>;

    Box(QWidget *parent, Kind kind = Plain, const QFont *font = nullptr, const QString &text = "");
    Kind kind;
    const QFont *face;
    const QImage *image = nullptr;
    QColor back = BG, fore = FG, edge = BG, chosen = BLUE, faded = FADED;
    int wide = 0, high = 0;                      // characters, or pixels round an image
    int padx = 1, pady = 1, border, ring;
    Qt::Alignment anchor = Qt::AlignCenter;
    bool on = false;                             // for a Toggle, Tick or Dot
    bool ready = false, chief = false;           // a Button that Enter will press, and the default one
    int repeat = 0;                              // a Button held down repeats, after 300 ms
    Mouse pressed, doubled;
    std::function<void()> clicked, entered, left;

    const QString &text() const { return words; }
    void set_text(const QString &);
    void set_image(const QImage *);
    void set_back(const QColor &);
    void set_fore(const QColor &);
    void set_edge(const QColor &);
    void set_on(bool);
    QSize sizeHint() const override;
    QSize minimumSizeHint() const override { return sizeHint(); }

protected:
    void paintEvent(QPaintEvent *) override;
    void mousePressEvent(QMouseEvent *) override;
    void mouseReleaseEvent(QMouseEvent *) override;
    void mouseMoveEvent(QMouseEvent *) override;
    void mouseDoubleClickEvent(QMouseEvent *) override;
    void enterEvent(QEnterEvent *) override;
    void leaveEvent(QEvent *) override;

private:
    QString words;
    bool down = false, over = false;
    QTimer timer;
};

// A box to type in. ring is the space round the text.
class Entry : public QLineEdit {
public:
    Entry(QWidget *parent, const QFont *font, int chars, const QColor &back = DARK, const QColor &fore = FG, int ring = 1);
    const QFont *face;
    int chars, ring, above = 0;                  // above: more space over and under it
    bool sunk = false;                           // a line over it, and down its left
    void set_back(const QColor &);
    std::function<void()> focused, left;
    QSize sizeHint() const override;
    QSize minimumSizeHint() const override { return sizeHint(); }
protected:
    void focusInEvent(QFocusEvent *) override;
    void focusOutEvent(QFocusEvent *) override;
    void paintEvent(QPaintEvent *) override;
private:
    QColor back, fore;
};

// A number with a pair of small arrows: 1.4 to 5.0 in steps of 0.1
class Spin : public QWidget {
public:
    Spin(QWidget *parent, const QFont *font);
    Entry *box;
    QSize sizeHint() const override;
protected:
    void paintEvent(QPaintEvent *) override;
    void resizeEvent(QResizeEvent *) override;
    void mousePressEvent(QMouseEvent *) override;
    void mouseReleaseEvent(QMouseEvent *) override;
    bool eventFilter(QObject *, QEvent *) override;
private:
    void step(int);
    int held = 0;
    QTimer timer;
};

// A slider: a trough with a block in it
class Slider : public QWidget {
public:
    explicit Slider(QWidget *parent);
    std::function<void(int)> moved;
    int value = 0, last = 0;
    void set(int value, int last);
    QSize sizeHint() const override { return {100, 18}; }
protected:
    void paintEvent(QPaintEvent *) override;
    void mousePressEvent(QMouseEvent *) override;
    void mouseMoveEvent(QMouseEvent *) override;
    void mouseReleaseEvent(QMouseEvent *) override;
private:
    int block_at() const;
    void step();
    int grabbed = -1, going = 0;
    QTimer timer;
};

// A box with a title in its top edge
class Group : public QWidget {
public:
    Group(QWidget *parent, const QFont *font, const QString &title);
protected:
    void paintEvent(QPaintEvent *) override;
private:
    const QFont *face;
    QString title;
};
