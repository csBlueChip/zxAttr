#include "app.h"
#include "others.h"
#include <QApplication>
#include <QCloseEvent>
#include <QDir>
#include <QElapsedTimer>
#include <QFileInfo>
#include <QFontDatabase>
#include <QGridLayout>
#include <QMenuBar>
#include <QPainter>
#include <QScreen>
#include <QValidator>
#include <cmath>

// name, key, icon, what it is for, and what the keys do with it
static const struct { const char *name; Qt::Key key; const char *icon, *what; QStringList keys; } TOOLS[] = {
    {"Pencil", Qt::Key_N, "pencil", "Draw Freehand", {"Ctrl - the other brightness"}},
    {"Select", Qt::Key_S, "select", "Select",
     {"Shift - a patch of one colour", "Ctrl - add, or take away", "Ctrl+Shift - add a patch",
      "Shift+double-click - join diagonals too"}},
    {"Line", Qt::Key_L, "line", "Draw Line", {"Ctrl - the other brightness"}},
    {"Eraser", Qt::Key_E, "erase", "Erase", {"Double-click - erase the whole selection"}},
    {"Rectangle", Qt::Key_R, "rectangle", "Draw Rectangle",
     {"Shift - fill it", "Ctrl - the other brightness", "Ctrl+Shift - both"}},
    {"Circle", Qt::Key_C, "circle", "Draw Circle",
     {"Shift - fill it", "Ctrl - the other brightness", "Ctrl+Shift - both"}},
    {"Fill", Qt::Key_F, "fill", "Fill", {"Ctrl - the other brightness"}},
    {"Replace", Qt::Key_X, "replace", "Replace Colour",
     {"Right button - swap the colours round", "Ctrl - the other brightness"}},
    {"Text", Qt::Key_T, "text", "Type Text", {"Alt - print over (OVER 1)", "Right button - remove a character"}}};

constexpr int BASE_W = 1240, BASE_H = 730;       // starting window at 96 dpi
constexpr int MIN_FONT = 7, MAX_FONT = 40;       // panel text height in pixels
constexpr int MIN_CELL = 10;

// ---------------------------------------------------------------- building the window

namespace {
// The part of the window under the menus. It only needs to fill itself in
class Body : public QWidget {
public:
    explicit Body(App *a) : QWidget(a), app(a) { setFocusPolicy(Qt::StrongFocus); }
protected:
    void resizeEvent(QResizeEvent *) override { app->layout_all(); }
    void paintEvent(QPaintEvent *) override { QPainter(this).fillRect(rect(), BG); }
    bool focusNextPrevChild(bool) override { return false; }
private:
    App *app;
};

// Only what can go in the steg
class NameRule : public QValidator {
public:
    using QValidator::QValidator;
    State validate(QString &s, int &) const override
    {
        QString end = s;
        while (end.endsWith(' '))
            end.chop(1);
        return !s.startsWith(' ') && clean_name(s) == end && s.size() <= NAME_LIMIT ? Acceptable : Invalid;
    }
};

QString capital(const QString &word) { return word.left(1).toUpper() + word.mid(1); }

QBoxLayout *line_up(QWidget *parent, QBoxLayout::Direction way = QBoxLayout::LeftToRight)
{
    auto *l = new QBoxLayout(way, parent);
    l->setContentsMargins(0, 0, 0, 0);
    l->setSpacing(0);
    return l;
}
} // namespace

App::App()
{
    face = QApplication::font();
    face.setPixelSize(12);
    face.setKerning(false);                      // as Windows draws it
    palette_face = clip_face = face;
#ifdef Q_OS_WIN
    fixed_face = QFont(QFontDatabase::hasFamily("Courier New") ? "Courier New" : "Liberation Mono");
#else
    fixed_face = QFontDatabase::systemFont(QFontDatabase::FixedFont);
#endif
    icons.resize(15);
    export_choices = ExportWindow::defaults();
    flash_timer.setTimerType(Qt::PreciseTimer);
    flash_timer.setSingleShot(true);
    connect(&flash_timer, &QTimer::timeout, this, &App::flash);
    used_timer.setSingleShot(true);
    connect(&used_timer, &QTimer::timeout, this, [this] { flash_used(used_times); });

    body = new Body(this);
    setCentralWidget(body);
    status_bar = new Box(body, Box::Label, &face);
    status_bar->anchor = Qt::AlignLeft | Qt::AlignVCenter;
    status_bar->padx = 8;
    status_bar->pady = 4;
    where = new Box(status_bar);                 // goes over the top of that
    where->hide();
    for (Box *&place : places) {
        place = new Box(where, Box::Label, &face);
        place->anchor = Qt::AlignLeft | Qt::AlignVCenter;
        place->padx = 0;
        place->pady = 4;
    }
    area = new Box(body);
    for (Box *&edge : edges)
        edge = new Box(area);
    screen = new Screen(area, this, true);
    for (int n = 0; n < 3; ++n) {
        clips[n] = new Screen(area, this, false);
        build_clip(n);
    }
    build_strip();
    build_menu();
    build_top();
    build_panel();
    fit_window();
    body->setFocus();
    refresh();
}

// Show some words in the status bar while the mouse is over a widget, in yellow. Then put back what
// was there, unless something else has been said since. See eventFilter()
void App::explain(QWidget *w, const QString &words)
{
    w->setProperty("tip", words);
    w->installEventFilter(this);
}

void App::set_status(const QString &words) { say(words, MESSAGE); }

void App::say(const QString &words, Said kind)
{
    said = kind;
    status_bar->set_text(words);
    status_bar->set_fore(kind == TIP ? YELLOW : FG);
    where->setVisible(kind == PLACE);
}

// Which square the mouse is on, and what is there.
void App::show_place(QPoint p, int a)
{
    const QStringList words{QString("row %1").arg(p.y()), QString("col %1").arg(p.x()), QString("ink ") + NAMES[a & 7],
                            QString("paper ") + NAMES[a >> 3 & 7], QString("bright %1").arg(bool(a & BRIGHT)),
                            QString("attr %1").arg(a)};
    for (int n = 0; n < 6; ++n)
        places[n]->set_text(words[n]);
    say(words[0] + ", " + words.mid(1).join("   "), PLACE);
}

void App::build_menu()
{
    bar = menuBar();
    bar->setNativeMenuBar(false);
    auto add = [this](QMenu *m, const QString &words, auto what) { m->addAction(words, this, what); };
    QMenu *file = bar->addMenu("File"), *edit = bar->addMenu("Edit"), *tools = bar->addMenu("Tools"),
          *helps = bar->addMenu("Help");
    add(file, "New\tCtrl+N", [this] { new_picture(); });
    add(file, "Open .bin, .tap or .tzx...\tCtrl+O", [this] { open(); });
    add(file, "Browse tape...", [this] { open(true); });
    file->addSeparator();
    add(file, "Save\tCtrl+S", [this] { save(); });
    add(file, "Save as...\tCtrl+Shift+S", [this] { save(true); });
    add(file, "Export...\tCtrl+E", [this] { export_files(); });
    file->addSeparator();
    add(file, "Exit", [this] { close(); });
    add(edit, "Undo\tCtrl+Z", [this] { undo(); });
    add(edit, "Redo\tCtrl+Y", [this] { redo(); });
    edit->addSeparator();
    add(edit, "Cut\tCtrl+X", [this] { cut(); });
    add(edit, "Copy\tCtrl+C", [this] { copy(); });
    add(edit, "Cut everything\tCtrl+Shift+X", [this] { cut(true); });
    add(edit, "Copy everything\tCtrl+Shift+C", [this] { copy(true); });
    add(edit, "Paste\tCtrl+V", [this] { paste(); });
    add(edit, "Delete\tDel", [this] { remove(); });
    edit->addSeparator();
    add(edit, "Select all\tCtrl+A", [this] { select_all(); });
    add(edit, "Swap ink and paper\tW", [this] { swap(); });
    add(edit, "Duplicate to the other layer\tCtrl+D", [this] { duplicate(); });
    add(edit, "Move paper up to ink\tPgUp", [this] { promote(PAPER); });
    add(edit, "Move ink down to paper\tPgDn", [this] { promote(INK); });
    edit->addSeparator();
    add(edit, "Clear picture...", [this] { clear(); });
    add(tools, "Merge...", [this] { merge(); });
    add(tools, "Peek at the steg...", [this] { peek(); });
    add(helps, "Keys...\tF1", [this] { help(); });
}

// The row of buttons over the tools and the main screen.
void App::build_top()
{
    top = new Box(body);
    row = new Box(top);
    struct Item { const char *words; const char *tip; std::function<void()> what; };
    const QList<Item> items{
        {"NEW", "New picture", [this] { new_picture(); }},
        {"OPEN #", "Open a .bin, .tap or .tzx", [this] { open(); }},
        {"CAT", "Browse a tape", [this] { open(true); }},
        {"", "", {}},
        {"SAVE", "Save. Shift-click or right-click: save as", {}},
        {"SCREEN$", "Export", [this] { export_files(); }},
        {"MERGE", "Merge pictures into a slideshow", [this] { merge(); }},
        {"", "", {}},
        {"LIST", "The keys (F1)", [this] { help(); }},
        {"PEEK", "What is in the steg", [this] { peek(); }}};
    for (const Item &item : items) {
        if (!*item.words) {
            (new Box(row))->back = QColor(0x55, 0x55, 0x5e);
            continue;
        }
        auto *b = new Box(row, Box::Button);
        b->back = BUTTON;
        b->set_image(top_labels.get(item.words));
        explain(b, item.tip);
        b->clicked = item.what;
        if (QString(item.words) == "SAVE") {
            b->pressed = [this, b](QMouseEvent *e) {
                b->setProperty("shift", e->modifiers().testFlag(Qt::ShiftModifier));
                if (e->button() == Qt::RightButton)
                    QTimer::singleShot(0, this, [this] { save(true); });
            };
            b->clicked = [this, b] { save(b->property("shift").toBool()); };
        }
    }
}

// [ NEW ] [ OPEN # ] [ CAT ] | [ SAVE ] ... with every space as wide as a character.
void App::place_top(int room)
{
    QList<QPair<QWidget *, QRect>> places;
    int high = 0, x = 0, space = 0;
    for (int scale = top_scale; scale > 0; --scale) {
        top_labels.resize(scale);
        space = 8 * scale;
        high = 22 * scale + 2;
        x = 0;
        places.clear();
        for (QObject *child : row->children()) {
            auto *b = static_cast<Box *>(child);
            const int wide = b->image ? b->image->width() + 2 * space + 2 : 2 * scale;
            places << qMakePair(b, QRect(x, 0, wide, high));
            x += wide + space;
        }
        if (x - space <= room)
            break;
    }
    for (const auto &[w, r] : places) {
        w->setGeometry(r);
        w->update();
    }
    row->setGeometry(12, (top_height - high) / 2, x - space, high);
}

void App::build_panel()
{
    panel = new Box(body);
    auto *all = line_up(panel, QBoxLayout::TopToBottom);
    all->setContentsMargins(12, 8, 12, 8);
    auto add_row = [&] {
        auto *r = new Box(panel);
        all->addWidget(r);
        return line_up(r);
    };
    auto heading = [&](const QString &words) {
        all->addSpacing(8);
        auto *r = add_row();
        auto *l = new Box(r->parentWidget(), Box::Label, &face, words);
        l->fore = GREY;
        r->addWidget(l, 0, Qt::AlignVCenter);
        r->addStretch();
        all->addSpacing(2);
        return r;
    };
    auto toggles = [&] {                         // two columns
        auto *box = new Box(panel);
        auto *g = new QGridLayout(box);
        g->setContentsMargins(1, 1, 1, 1);
        g->setSpacing(2);
        g->setColumnStretch(0, 1);
        g->setColumnStretch(1, 1);
        all->addWidget(box);
        pairs << g;
        return g;
    };
    auto toggle = [&](QGridLayout *g, int n, const QString &words, const QImage *image) {
        auto *b = new Box(g->parentWidget(), Box::Toggle, &face, words);
        b->back = BUTTON;
        b->padx = 8;
        b->pady = 4;
        b->set_image(image);
        g->addWidget(b, n / 2, n % 2);
        return b;
    };
    auto tick = [&](QWidget *parent, const QString &words, const QString &tip, const char *icon,
                    std::function<void()> flip) {
        auto *b = new Box(parent, Box::Tick, &face, icon ? " " + words : words);
        b->anchor = Qt::AlignLeft | Qt::AlignVCenter;
        if (icon)
            b->set_image(icons[icon]);
        b->clicked = [this, flip] { flip(); refresh(); };
        explain(b, tip);
        return b;
    };
    auto box = [&](QGridLayout *g, int index, int r, int c) {
        auto *b = new Box(g->parentWidget(), Box::Label, &face);
        b->wide = 5;
        b->high = 1;
        b->ring = 3;
        b->back = colour(index);
        b->fore = (index & 7) < 4 ? Qt::white : Qt::black;
        g->addWidget(b, r, c, Qt::AlignCenter);
        return b;
    };
    auto grid = [&] {
        auto *b = new Box(panel);
        auto *g = new QGridLayout(b);
        g->setContentsMargins(0, 0, 0, 0);
        g->setSpacing(0);
        all->addWidget(b, 0, Qt::AlignHCenter);
        return g;
    };

    heading("LAYER");
    auto *g = toggles();
    for (Layer l : {PAPER, INK}) {
        Box *b = layer_buttons[l] = toggle(g, l, "", labels.get(QString(layer_name(l)).toUpper(), layer_name(l)));
        b->clicked = [this, l] {
            layer = l;
            settle();
            refresh();
        };
    }
    explain(layer_buttons[PAPER], "Draw on the paper layer (P)");
    explain(layer_buttons[INK], "Draw on the ink layer (I)");
    auto *r = add_row();
    ghost_tick = tick(r->parentWidget(), "Ghost layer (H)", "Show Hidden: dots of the other layer (H)", "ghost",
                      [this] { screen->ghost = !screen->ghost; });
    words_tick = tick(r->parentWidget(), "Text (Ctrl+T)", "Show Text, and work on it (Ctrl+T)", "text",
                      [this] { screen->words = !screen->words; });
    r->addWidget(ghost_tick);
    r->addStretch();
    r->addWidget(words_tick);

    heading("COLOUR - left / right mouse button");
    g = grid();
    for (int i = 0; i < 8; ++i) {                // bright above dim, with a gap between 0-3 and 4-7
        const int c = i % 4, from = i < 4 ? 1 : 4;
        g->addWidget(new Box(g->parentWidget(), Box::Label, &face, QString("%1=%2").arg(i).arg(SHORT[i])),
                     i < 4 ? 0 : 6, c, Qt::AlignCenter);
        for (int index : {i + 8, i}) {
            Box *b = colour_boxes[index] = box(g, index, from + (index < 8), c);
            explain(b, (index > 7 ? QString("Bright ") + NAMES[i] : capital(NAMES[i]))
                           + ": left-click for L, right-click for R");
            b->pressed = [this, index](QMouseEvent *e) {
                if (e->button() == Qt::LeftButton || e->button() == Qt::RightButton) {
                    colours[e->button() == Qt::LeftButton ? 1 : 3] = index;
                    refresh();
                }
            };
        }
    }
    g->setRowMinimumHeight(3, 8);
    keep_tick = tick(panel, "Keep each cell's own BRIGHT (B)",
                     "Drawing doesn't change how bright a square is, except with Ctrl (B)", nullptr, [this] { keep = !keep; });
    all->addWidget(keep_tick);

    heading("TOOL");
    g = toggles();
    int n = 0;
    for (const auto &t : TOOLS) {
        Box *b = toggle(g, n++, QString(" %1 (%2)").arg(t.name).arg(QChar(ushort(t.key))), icons[t.icon]);
        b->anchor = Qt::AlignLeft | Qt::AlignVCenter;
        b->clicked = [this, name = QString(t.name)] { set_tool(name); };
        tool_buttons[t.name] = b;
        explain(b, QString("%1 (%2)").arg(t.what).arg(QChar(ushort(t.key))));
        new Popup(b, &face, t.what, t.keys);
    }

    r = heading("BORDER / CLS");
    clear_button = new Box(r->parentWidget(), Box::Button);
    clear_button->back = BUTTON;
    clear_button->set_image(labels.get("CLS", "clear"));
    clear_button->clicked = [this] { clear(); };
    explain(clear_button, "Empty the picture, after asking");
    r->addWidget(clear_button);
    g = grid();
    for (int i = 0; i < 8; ++i) {
        Box *b = border_boxes[i] = box(g, i, i / 4, i % 4);
        b->set_text(QString::number(i));
        explain(b, QString("%1 border (Ctrl+%2)").arg(capital(NAMES[i])).arg(i));
        b->pressed = [this, i](QMouseEvent *e) {
            if (e->button() != Qt::LeftButton)
                return;
            const auto before = state();
            screen->picture.border = i;
            commit(before);
        };
    }

    all->addSpacing(14);
    r = add_row();
    view_button = new Box(r->parentWidget(), Box::Button);
    view_button->back = BLUE;
    view_button->clicked = [this] { toggle_flash(); };
    view_button->set_image(labels.get("RUN FLASH", "flash"));
    labels.get("STOP", "stop");
    explain(view_button, "See it flash, as it will on a Spectrum (V)");
    flash_ghost_tick = tick(r->parentWidget(), "Ghost", "Show Hidden while it flashes too (H)", "ghost",
                            [this] { screen->flash_ghost = !screen->flash_ghost; });
    r->addWidget(view_button, 1, Qt::AlignVCenter);
    r->addSpacing(8);
    r->addWidget(flash_ghost_tick, 0, Qt::AlignVCenter);
    all->addStretch();
}

// Over the border: the picture's name at the top left, a warning beside it, how many squares are
// plotted at the bottom left, and how full the steg is at the bottom right.
void App::build_strip()
{
    strip = new Box(area);
    plotting = new Box(area);
    full = new Box(area);
    for (Box *b : {strip, plotting, full})
        line_up(b)->setContentsMargins(6, 3, 6, 3);
    auto label = [this](QWidget *parent, const QString &words, const QColor &back = BG, int padx = 0) {
        auto *l = new Box(parent, Box::Label, &face, words);
        l->padx = padx;
        l->pady = l->border = 0;
        l->back = back;
        auto *line = static_cast<QBoxLayout *>(parent->layout());
        line->addWidget(l, 0, Qt::AlignVCenter);
        line->addSpacing(5);
        return l;
    };
    label(strip, "Name:");
    name_box = new Entry(strip, &face, NAME_LIMIT, DARK, FG, 2);
    name_box->setValidator(new NameRule(name_box));
    name_box->focused = [this] { start_name(); };
    name_box->left = [this] { finish_name(); };
    connect(name_box, &QLineEdit::textChanged, this, [this](const QString &t) {
        const QString name = t.trimmed();
        if (name != screen->picture.name) {
            screen->picture.name = name;
            refresh();
        }
    });
    strip->layout()->addWidget(name_box);
    static_cast<QBoxLayout *>(strip->layout())->addSpacing(5);
    explain(name_box, "The name to steg, and the default file name. Red: there is no room to steg it");
    signed_mark = label(strip, "[+ver]");
    explain(signed_mark, "zxattr's version goes in the steg too. Red: there is no room for it");

    warnings = {speccy(LOST, 1, 2), speccy(LOST, 2, 2)};
    lost = new Box(area, Box::Label);
    lost->border = 0;
    lost->hide();
    auto pair = [&](QWidget *parent) {           // a box with two numbers in it
        auto *both = new Box(parent);
        both->back = DARK;
        line_up(both);
        auto *line = static_cast<QBoxLayout *>(parent->layout());
        line->addWidget(both);
        line->addSpacing(5);
        Box *first = label(both, "", DARK, 4);
        label(both, "|", DARK)->fore = GREY;
        return std::pair(first, label(both, "", DARK, 4));
    };
    label(full, "Steg: Used");
    used_label = label(full, "", DARK, 4);
    label(full, "Available");
    std::tie(signed_label, free_label) = pair(full);
    label(full, "Slack");
    slack_label = label(full, "", DARK, 4);
    label(plotting, "Plotted");
    plotted_label = label(plotting, "", DARK, 4);
    label(plotting, "Available");
    std::tie(safe_label, most_label) = pair(plotting);
    explain(used_label, "How many bytes the text takes");
    explain(signed_label, "Room for text, if the name and version are to go in the steg too");
    explain(free_label, "The most text there is room for, without the name and version");
    explain(slack_label, "Solid squares left over, too few to hold another byte");
    explain(plotted_label, "How many squares have different ink and paper");
    explain(safe_label, "The most you can plot without losing the name or version, if they still fit");
    explain(most_label, "The most you can plot without losing any text, if the name and version can go");
}

Box *App::clip_button(int n, const char *icon, const QString &tip, std::function<void()> what)
{
    auto *b = new Box(area, Box::Label);
    b->back = BUTTON;
    b->set_image(small_icons[icon]);
    b->pressed = [what = std::move(what)](QMouseEvent *e) { if (e->button() == Qt::LeftButton) what(); };
    explain(b, QString("Clipboard %1: %2").arg(n + 1).arg(tip));
    return b;
}

// The buttons either side of a clipboard, and what goes under it: its name and version, and its steg.
void App::build_clip(int n)
{
    Screen *s = clips[n];
    auto show = [this, s](int view) {
        settle();
        s->view = view;
        run_flash();
        refresh();
    };
    auto flip = [this, s](bool Screen::*setting) {
        settle();
        s->*setting = !(s->*setting);
        refresh();
    };
    clip_moves[n] = {clip_button(n, "left", "COPY TO MAIN", [=, this] { take(n); }),
                     clip_button(n, "swap", "SWAP WITH MAIN", [=, this] { trade(s); }),
                     clip_button(n, "right", "COPY FROM MAIN", [=, this] { give(n); }),
                     clip_button(n, "remove", "EMPTY", [=, this] { empty(n); })};
    const struct { char key; const char *icon; std::function<void()> what; const char *tip; } buttons[] = {
        {'I', "ink", [=] { show(SHOW_INK); }, "Show Ink, and work on it"},
        {'P', "paper", [=] { show(SHOW_PAPER); }, "Show Paper, and work on it"},
        {'G', "ghost", [=] { flip(&Screen::ghost); }, "Show Hidden: dots of the other layer"},
        {'T', "text", [=] { flip(&Screen::words); }, "Show Text, and work on it"},
        {'#', "grid", [=] { flip(&Screen::squared); }, "Show Grid"},
        {'F', "flash", [=] { show(SHOW_FLASH); }, "FLASH, and work on both layers"},
        {'S', "save", [=, this] { save_clip(n); }, "SAVE as .bin"},
        {'L', "load", [=, this] {
            settle();
            if (!safe_to_discard(n))
                return;
            if (const auto found = ask_picture()) {
                const auto before = state();
                selection.reset();
                floating.reset();
                s->put(found->first);
                commit(before);
                set_status(found->second);
            }
        }, "LOAD a .bin, .tap or .tzx"}};
    for (const auto &item : buttons) {
        Box *b = clip_button(n, item.icon, item.tip, item.what);
        b->setProperty("order", clip_buttons[n].size());
        clip_buttons[n][item.key] = b;
    }
    auto label = [&](QWidget *parent, const QString &words) {
        auto *l = new Box(parent, Box::Label, &clip_face, words);
        l->padx = l->pady = l->border = 0;
        return l;
    };
    Line &l = lines[n];
    l.row = new Box(area);
    auto *along = line_up(l.row);
    l.name = label(l.row, "");
    l.name->setMinimumWidth(1);
    l.count = label(l.row, "");
    along->addWidget(l.name, 1, Qt::AlignVCenter);
    along->addWidget(l.count, 0, Qt::AlignVCenter);
    explain(l.count, QString("Clipboard %1: ").arg(n + 1) + "bytes of text used / free + spare squares");
}

// ---------------------------------------------------------------- sizing

// Work out again how big everything in it wants to be
static QSize fresh(QWidget *w)
{
    for (QWidget *child : w->findChildren<QWidget *>())
        child->updateGeometry();
    for (QLayout *l : w->findChildren<QLayout *>())
        l->invalidate();
    return w->layout()->sizeHint();
}

QSize App::panel_size() { return fresh(panel); }

// Measure the panel at two text sizes, so any size can be predicted.
void App::fit_window()
{
    for (const auto &[label, widest] : {std::pair(used_label, 888), {signed_label, 88}, {free_label, 88}, {slack_label, 8},
                                        {plotted_label, 888}, {safe_label, 888}, {most_label, 888}})
        label->set_text(QString::number(widest));
    auto measure = [this](int size) {
        set_text_size(size);
        return std::pair(panel_size() + QSize(0, top_height), fresh(plotting).width() + fresh(full).width() + 20);
    };
    const auto [a, small] = measure(10);
    const auto [b, large] = measure(20);
    const double lines = (large - small) / 10.0 * MIN_FONT + small - (large - small);
    slope_w = (b.width() - a.width()) / 10.0;
    base_w = a.width() - (b.width() - a.width());
    slope_h = (b.height() - a.height()) / 10.0;
    base_h = a.height() - (b.height() - a.height());
#ifdef Q_OS_WIN
    const double dpi = QGuiApplication::primaryScreen()->logicalDotsPerInch() / 96;
#else
    const double dpi = 1;
#endif
    const QSize desk = QGuiApplication::primaryScreen()->size();
    const int w = int(std::min(BASE_W * dpi, desk.width() * 0.9)), h = int(std::min(BASE_H * dpi, desk.height() * 0.85));
    const int menu = bar->sizeHint().height();
    text_size = 0;
    setMinimumSize(even_round(slope_w * MIN_FONT + base_w + std::max<double>((COLS + 2) * MIN_CELL, lines)
                              + clip_sizes(MIN_CELL).column),
                   even_round(slope_h * MIN_FONT + base_h + 8) + menu);
    resize(w, h + menu);
}

void App::set_text_size(int size)
{
    text_size = size;
    face.setPixelSize(size);
    strip_height = line_of(face).height + 14;
    int x = 0;                                   // each part of where the mouse is, as wide as it can be
    for (int n = 0; n < 6; ++n) {
        int widest = width_of(face, QStringList{"row 88", "col 88", "", "", "bright 8", "attr 888"}[n]);
        for (const char *name : NAMES)
            if (n == 2 || n == 3)
                widest = std::max(widest, width_of(face, QString(n == 2 ? "ink " : "paper ") + name));
        places[n]->setGeometry(x + (n ? 0 : 8), 0, widest + size, line_of(face).height + 12);
        x += widest + size + (n ? 0 : 8);
    }
    icons.resize(even_round(size * 1.2));
    top_scale = std::max(1, even_round(size / 12.0));
    labels.resize(top_scale, icons.size);
    for (QGridLayout *g : pairs) {               // both columns as wide as the widest button
        int widest = 0;
        for (int i = 0; i < g->count(); ++i)
            widest = std::max(widest, g->itemAt(i)->widget()->sizeHint().width());
        g->setColumnMinimumWidth(0, widest);
        g->setColumnMinimumWidth(1, widest);
    }
    // as wide as its longer label, so the window doesn't shift when it changes
    view_button->wide = labels.get("RUN FLASH", "flash")->width() + 12;
    clear_button->wide = labels.get("CLS", "clear")->width() + 16 * top_scale;
    top_height = 22 * top_scale + 12;
    name_box->set_back(name_box->palette().color(QPalette::Base));
}

// The largest text that fits the height and keeps the panel under a quarter of the width, then
// everything else in what is left.
void App::layout_all()
{
    const int w = body->width(), h = body->height();
    int size = int(std::min((w * 0.24 - base_w) / slope_w, (h - base_h - 4) / slope_h));
    size = std::min(std::max(size, MIN_FONT), MAX_FONT);
    if (size != text_size) {
        set_text_size(size);                     // the prediction can be a little out
        while (panel_size().height() + top_height > h && size > MIN_FONT)
            set_text_size(--size);
    }
    const bool only = picture_only();
    for (QWidget *x : {top, panel, static_cast<QWidget *>(status_bar)})
        x->setVisible(!only);
    bar->setVisible(!only);
    if (only) {
        arrange(body->rect());
        return;
    }
    const int side = panel_size().width(), under = status_bar->sizeHint().height();
    top->setGeometry(0, 0, w, top_height);
    panel->setGeometry(0, top_height, side, h - top_height);
    panel->layout()->activate();
    status_bar->setGeometry(side, h - under, w - side, under);
    where->setGeometry(status_bar->rect());
    arrange({side, top_height, w - side, h - top_height - under});
}

// For a main cell size: clipboard cell, button size, spacing, column width.
App::Sizes App::clip_sizes(int cell)
{
    const int small = std::max(2, (cell - 1) / 3);           // always under a third
    const int button = std::max(13, ROWS * small / 8), pad = std::max(4, cell / 3);
    return {small, button, pad, COLS * small + 2 * button + 4 * pad};
}

// Whole-pixel square cells, with at least one cell of border round the picture.
void App::arrange(const QRect &where)
{
    const int w = where.width(), h = where.height();
    const bool hide = picture_only();
    area->setGeometry(where);
    int c = std::max(4, std::min(w / (COLS + 2), h / (ROWS + 2)));
    if (!hide)
        c = std::max(4, std::min(c, (h - 2 * strip_height) / ROWS));
    while (!hide && c > 4 && (COLS + 2) * c + clip_sizes(c).column > w)
        --c;
    const Sizes s = clip_sizes(c);
    const int column = hide ? 0 : s.column;
    if (!hide) {
        small_icons.resize(even_round(s.button * 0.72));
        clip_face.setPixelSize(std::max(7, std::min(text_size, even_round(s.small * 1.8))));
    }
    screen->place({0, 0, w - column, h}, c);
    const int line = line_of(clip_face).height + 6, slot = std::max(ROWS * s.small, 8 * s.button) + line;
    const int gap = std::max(4, int(std::floor((ROWS * c - 3 * slot) / 2.0)));       // line up with the picture
    const int first = std::max(0, int(std::floor((h - 3 * slot - 2 * gap) / 2.0)));
    for (int n = 0; n < 3; ++n) {
        const int x = w - column + s.button + 2 * s.pad, y = first + n * (slot + gap), wide = COLS * s.small, high = ROWS * s.small;
        for (QWidget *b : QList<QWidget *>{clips[n], lines[n].row, edges[n]})
            b->setVisible(!hide);
        for (Box *b : clip_buttons[n]) {
            b->setVisible(!hide);
            b->setGeometry(x + wide + s.pad, y + b->property("order").toInt() * s.button, s.button, s.button - 1);
            b->update();
        }
        for (int i = 0; i < clip_moves[n].size(); ++i) {
            Box *b = clip_moves[n][i];
            b->setVisible(!hide);
            b->setGeometry(x - s.pad - s.button, y + i * s.button, s.button, s.button - 1);
            b->update();
        }
        if (hide)
            continue;
        clips[n]->place({x, y, wide, high}, s.small);
        edges[n]->setGeometry(x - 2, y - 2, wide + 4, high + 4);
        for (Box *b : {lines[n].name, lines[n].count})
            b->updateGeometry();
        lines[n].row->setGeometry(x - 2, y + high + 3, wide + 4, line - 3);
        lines[n].row->layout()->activate();
    }
    refresh();
    if (!hide)                                   // over the tools and the main screen
        place_top(panel->width() + screen->width() - 12);
}

void App::place_strips()
{
    const bool hide = picture_only();
    for (Box *b : {strip, plotting, full})
        b->setVisible(!hide);
    lost->setVisible(!hide && screen->overflows());
    if (hide)
        return;
    const int right = screen->width(), bottom = screen->height() - 4;
    const QSize s = fresh(strip), p = fresh(plotting), u = fresh(full);
    strip->setGeometry(QRect(QPoint(6, 4), s));
    plotting->setGeometry(QRect(QPoint(6, bottom - p.height()), p));
    full->setGeometry(QRect(QPoint(right - 6 - u.width(), bottom - u.height()), u));
    for (Box *b : {strip, plotting, full})
        b->layout()->activate();
    // the warning is as big as there is room for, in the middle of what's left of the top line
    const int left = 6 + s.width();
    lost->set_image(&warnings[warnings[1].width() + 28 <= right - left]);
    const int wide = lost->sizeHint().width() + 16;
    lost->setGeometry((left + right) / 2 - wide / 2, 4, wide, s.height());
}

void App::toggle_fullscreen()
{
    setWindowState(windowState() ^ Qt::WindowFullScreen);
}

void App::changeEvent(QEvent *e)
{
    QMainWindow::changeEvent(e);
    if (e->type() == QEvent::WindowStateChange && body)
        layout_all();
}

// ---------------------------------------------------------------- display

void App::refresh()
{
    if (!flashing())
        screen->view = layer;
    for (Screen *s : {screen, clips[0], clips[1], clips[2]}) {
        const auto [attrs, text] = with_floating(s);
        s->draw(attrs, text, phase);
        s->show_cross(s->cross_at);
    }
    screen->update();
    draw_outlines();
    for (int i = 0; i < 16; ++i) {
        // with Keep on, brightness is ignored, so a button marks both of its boxes
        QStringList marks;
        for (int button : {1, 3})
            if (colours[button] == i || (keep && (colours[button] & 7) == (i & 7)))
                marks << (button == 1 ? "L" : "R");
        colour_boxes[i]->set_text(marks.join('|'));
        colour_boxes[i]->set_edge(marks.isEmpty() ? BG : ACCENT);
    }
    for (int i = 0; i < 8; ++i)
        border_boxes[i]->set_edge(i == screen->picture.border ? ACCENT : BG);
    for (Layer l : {PAPER, INK})
        layer_buttons[l]->set_on(l == layer);
    for (auto t = tool_buttons.begin(); t != tool_buttons.end(); ++t)
        t.value()->set_on(t.key() == tool);
    ghost_tick->set_on(screen->ghost);
    words_tick->set_on(screen->words);
    flash_ghost_tick->set_on(screen->flash_ghost);
    keep_tick->set_on(keep);
    view_button->set_image(flashing() ? labels.get("STOP", "stop") : labels.get("RUN FLASH", "flash"));
    view_button->set_back(flashing() ? GREEN : BLUE);
    show_steg();
    for (int n = 0; n < 3; ++n) {
        Screen *s = clips[n];
        const Line &l = lines[n];
        const QMap<char, bool> on{{'I', s->view == SHOW_INK}, {'P', s->view == SHOW_PAPER}, {'F', s->view == SHOW_FLASH},
                                  {'G', s->ghost}, {'T', s->words}, {'#', s->squared}};
        for (auto i = on.begin(); i != on.end(); ++i)
            clip_buttons[n][i.key()]->set_back(i.value() ? BLUE : BUTTON);
        clip_buttons[n]['S']->set_back(s->unsaved() ? RED : BUTTON);
        edges[n]->set_back(colour(s->picture.border));
        const int used = s->used(), free = room(s->picture.attrs);
        l.count->set_text(counter(used, s->picture.attrs));
        l.count->set_fore(used > free ? colour(10) : used == free ? WARN : FG);
        const Picture &p = s->picture;
        QString words = !p.name.isEmpty() && !p.version.isEmpty() ? QString("%1 (%2)").arg(p.name, badge(p.version)) : p.name;
        const int space = l.row->width() - 8 - width_of(clip_face, l.count->text());
        while (words.size() > 1 && space > 0 && width_of(clip_face, words) > space)
            words = words.left(words.size() - 2) + QChar(0x2026);
        l.name->set_text(words);
        l.name->set_fore(used > free ? colour(10) : FG);
    }
    setWindowTitle(QString("%1%2 - zxattr %3").arg(screen->unsaved() ? "*" : "",
        screen->picture.name.isEmpty() ? "untitled" : screen->picture.name, VERSION));
}

// The lines over the border: see build_strip()
void App::show_steg()
{
    const Picture &p = screen->picture;
    if (name_box->text().trimmed() != p.name)
        name_box->setText(p.name);
    const int used = screen->used(), free = room(p.attrs), solid = int(solid_squares(p.attrs).size());
    const auto [named, fits] = signs(p.attrs, used, p.name);
    const QColor back = named || p.name.isEmpty() ? DARK : QColor(0xb0, 0x20, 0x20);
    if (name_box->palette().color(QPalette::Base) != back)
        name_box->set_back(back);
    signed_mark->set_fore(fits ? FG : WARN);
    // with fewer than five solid squares there is no room for the border, let alone text
    const int most = solid >= SPARE ? free : solid - SPARE;
    const int least = std::max(0, (solid - SPARE - 8 - 4 - 7 * int(p.name.size()) - 13) / 8);
    signed_label->set_text(QString::number(std::min(least, most)));
    signed_label->set_fore(fits && (named || p.name.isEmpty()) ? FG : WARN);
    free_label->set_text(QString::number(most));
    free_label->set_fore(used > free || solid < SPARE ? WARN : FG);
    used_label->set_text(QString::number(used));
    used_label->set_fore(used >= free ? WARN : FG);
    slack_label->set_text(QString::number(std::max(0, solid - SPARE) % 8));
    const Plots limit = plots(p.attrs, used, p.name);
    plotted_label->set_text(QString::number(limit.plotted));
    plotted_label->set_fore(limit.plotted >= limit.most ? WARN : FG);
    safe_label->set_text(QString::number(limit.safe));
    safe_label->set_fore(signed_label->fore);
    most_label->set_text(QString::number(limit.most));
    most_label->set_fore(limit.plotted > limit.most ? WARN : FG);
    place_strips();
}

// Flash the number twice: there was no room for that.
void App::flash_used(int times)
{
    used_timer.stop();
    used_label->set_back(times % 2 || !times ? DARK : WARN);
    used_label->set_fore(times % 2 || !times ? WARN : DARK);
    used_times = times - 1;
    if (times)
        used_timer.start(90);
    else
        refresh();
}

// Mark the selection, or the piece being pasted, on whichever screen has it. In Text mode, mark the
// caret, or whatever PEEK has chosen.
void App::draw_outlines()
{
    if (printed && !(printed->caret == caret && printed->picture.same(screen->picture)))
        printed.reset();
    Screen *where = selection ? selection->screen : nullptr;
    Cells cells = selection ? selection->cells : Cells();
    if (floating) {
        where = floating->screen;
        cells = floating->outline();
    } else if (caret && !flashing()) {
        where = screen;
        cells = printed ? printed->squares : Cells{*caret};
    }
    for (Screen *s : {screen, clips[0], clips[1], clips[2]})
        s->outline(s == where ? cells : Cells());
    if (peek_window)
        static_cast<PeekWindow *>(peek_window.data())->follow();
}

void App::toggle_flash()
{
    if (drag || band)
        return;
    settle();
    screen->view = flashing() ? int(layer) : int(SHOW_FLASH);
    screen->show_cross({});
    set_status(flashing() ? "Viewing - V or Esc to go back" : "");
    run_flash();
    layout_all();
}

static double now()
{
    static QElapsedTimer t;
    if (!t.isValid())
        t.start();
    return t.nsecsElapsed() / 1e9;
}

// One clock for every flashing screen, stopped when there are none.
void App::run_flash()
{
    bool needed = flashing();
    for (Screen *s : clips)
        needed |= s->view == SHOW_FLASH;
    if (needed && !flash_timer.isActive()) {
        due = now() + FLASH_SECONDS;
        flash_timer.start(even_round(FLASH_SECONDS * 1000));
    } else if (!needed) {
        flash_timer.stop();
        phase = PAPER;
    }
}

void App::flash()
{
    phase = other(phase);
    for (Screen *s : {screen, clips[0], clips[1], clips[2]}) {
        const auto [attrs, text] = with_floating(s);
        s->draw(attrs, text, phase);
    }
    due = std::max(due + FLASH_SECONDS, now());  // no drift, no catch-up burst
    flash_timer.start(std::max(1, even_round((due - now()) * 1000)));
}

// ---------------------------------------------------------------- editing

std::shared_ptr<State> App::state() const
{
    auto s = std::make_shared<State>();
    (*s)[0] = {screen->picture, screen->document};
    for (int n = 0; n < 3; ++n)
        (*s)[n + 1] = {clips[n]->picture, clips[n]->document};
    return s;
}

static bool same(const State &a, const State &b)
{
    for (size_t i = 0; i < a.size(); ++i)
        if (!a[i].picture.same(b[i].picture) || a[i].picture.version != b[i].picture.version || a[i].document != b[i].document)
            return false;
    return true;
}

void App::restore(const State &s)
{
    screen->put(s[0]);
    for (int n = 0; n < 3; ++n)
        clips[n]->put(s[n + 1]);
    refresh();
}

void App::commit(const std::shared_ptr<State> &before)
{
    for (Screen *s : {screen, clips[0], clips[1], clips[2]})
        s->picture.text = respaced(s->picture.text);
    if (!same(*before, *state())) {
        undo_stack << before;
        if (undo_stack.size() > 500)
            undo_stack.removeFirst();
        redo_stack.clear();
    }
    refresh();
}

void App::undo()
{
    finish_name();
    settle();
    step(undo_stack, redo_stack);
}

void App::redo() { step(redo_stack, undo_stack); }

void App::step(QList<std::shared_ptr<State>> &from, QList<std::shared_ptr<State>> &to)
{
    floating.reset();
    if (from.isEmpty() || drag) {
        refresh();
        return;
    }
    to << state();
    const auto back = from.takeLast();
    if (drawn.first == back && drawn.second == chosen_by())
        selection.reset();                       // the shape has gone, so this goes with it
    restore(*back);
}

// Paint with this button's colour. Black leaves BRIGHT alone: it looks the same either way, and
// changing it would alter the other layer. flip (Ctrl) uses the opposite BRIGHT; with Keep on it
// toggles each cell from how it was in original, so going over a cell twice changes nothing.
void App::paint(const QList<QPoint> &cells, int button, bool flip, const Attrs &original)
{
    Attrs &attrs = screen->picture.attrs;
    const int with = colours[button] & 7;
    const bool lit = colours[button] & 8;
    const int only = tool == "Replace" ? colours[4 - button] : -1;
    for (QPoint p : cells) {
        if (!on_screen(p))
            continue;
        const int i = at(p), here = layer_colour(attrs[i], layer);
        if (only >= 0 && ((here & 7) != (only & 7) || (!keep && only & 7 && here != only)))
            continue;
        int bright = -1;
        if (with && !keep)
            bright = lit != flip;
        else if (with && flip)
            bright = !(original[i] & BRIGHT);
        attrs[i] = quint8(set_layer(attrs[i], layer, with, bright));
    }
}

// ---- the name

void App::start_name()
{
    settle();
    caret.reset();
    renaming = state();
    refresh();
}

// One step to undo, however many letters were typed.
void App::finish_name()
{
    if (const auto before = std::exchange(renaming, nullptr))
        commit(before);
}

void App::replace(Screen *s, const Loaded &with)
{
    const auto before = state();
    selection.reset();
    floating.reset();
    caret.reset();
    s->put(with);
    commit(before);
}

// Copy a clipboard to the main picture: everything, steg included.
void App::take(int n)
{
    finish_name();
    settle();
    if (!safe_to_discard())
        return;
    replace(screen, clips[n]->copy());
    set_status(QString("Copied clipboard %1 to the main picture").arg(n + 1));
}

// Copy the main picture to a clipboard.
void App::give(int n)
{
    finish_name();
    settle();
    if (!safe_to_discard(n))
        return;
    replace(clips[n], screen->copy());
    set_status(QString("Copied the main picture to clipboard %1").arg(n + 1));
}

void App::empty(int n)
{
    finish_name();
    settle();
    if (!safe_to_discard(n))
        return;
    replace(clips[n], {});
    set_status(QString("Emptied clipboard %1").arg(n + 1));
}

// Swap a clipboard with the main picture: everything, steg included.
void App::trade(Screen *s)
{
    finish_name();
    settle();
    const auto before = state();
    selection.reset();
    floating.reset();
    caret.reset();
    const Loaded ours{screen->picture, screen->document};
    screen->put({s->picture, s->document});
    s->put(ours);
    commit(before);
}

// ---- text

// The squares that PEEK should mark: the caret's, or the ones selected on the picture.
Cells App::pointed() const
{
    if (floating)
        return {};
    if (caret && typing())
        return printed ? printed->squares : Cells{*caret};
    return selection && selection->screen == screen ? selection->cells : Cells();
}

// Mark the squares that what was chosen in PEEK prints on. In Text mode, put the caret on the first
// of them. Otherwise, select them.
void App::show_printed(const Cells &squares)
{
    printed.reset();
    if (!squares.isEmpty() && !typing()) {
        select(screen, squares);
        return;
    }
    if (!squares.isEmpty()) {
        selection.reset();
        floating.reset();
        caret = *std::min_element(squares.begin(), squares.end(), [](QPoint a, QPoint b) { return at(a) < at(b); });
        margin = caret->x();
        printed = Printed{caret, screen->picture, squares};
    }
    draw_outlines();
}

void App::set_tool(const QString &name)
{
    tool = name;
    tool_changed();
}

void App::tool_changed()
{
    settle();
    caret.reset();
    floating.reset();
    if (tool != "Select" && tool != "Fill" && tool != "Eraser")              // these work on the selection
        selection.reset();
    refresh();
    if (selection && tool != "Select")
        set_status(tool == "Fill" ? "Click inside the selection to fill it all. Esc removes it"
                                  : "Drag to erase inside the selection, or double-click to erase all of it. Esc removes it");
    if (tool == "Text") {
        if (!palette)
            palette = new Palette(this);
        palette->show();
        set_status("Click a square, then type, or pick from the Text window. Hold Alt to print over what is there");
    } else if (palette) {
        palette->hide();
    }
}

// Put some characters at the caret and move it along. 0 leaves a square empty. over prints them
// over what is there, as OVER 1 does.
void App::type_codes(const std::string &codes, bool over)
{
    if (!caret || flashing()) {
        set_status("Click a square on the picture first");
        return;
    }
    screen->words = true;
    const auto before = state();
    int i = at(*caret);
    bool some = false;
    for (char c : codes) {
        std::string &square = screen->picture.text[i];
        square = c == ' ' && !over ? " " : printed_over(over ? square : "", quint8(c));
        some |= c != 0;
        i = std::min(i + 1, SIZE - 1);
    }
    caret = QPoint(i % COLS, i / COLS);
    commit(before);
    if (some && screen->overflows())
        flash_used();
}

// A keyword with the spaces that the ROM will print round it.
void App::type_keyword(const QString &word, bool over)
{
    const QPoint p = caret.value_or(QPoint(0, 0));
    const std::string &before = p.x() ? screen->picture.text.at(at(p) - 1) : std::string();
    type_codes(spoken(165 + int(keywords().indexOf(word)), before.empty() || before == " "), over);
}

static const QMap<int, QPoint> ARROWS{
    {Qt::Key_Left, {-1, 0}}, {Qt::Key_Right, {1, 0}}, {Qt::Key_Up, {0, -1}}, {Qt::Key_Down, {0, 1}}};

// A key pressed while there is a caret. False if it isn't for typing.
bool App::type_key(QKeyEvent *e)
{
    const int k = e->key(), x = caret->x(), y = caret->y();
    QString typed = e->text();
    if (e->modifiers() & Qt::AltModifier && typed.isEmpty() && k >= 32 && k < 127)
        typed = QChar(k >= 'A' && k <= 'Z' && !(e->modifiers() & Qt::ShiftModifier) ? k + 32 : k);
    const ushort c = typed.size() == 1 ? typed[0].unicode() : 0;
    const int code = c == 0xa3 ? '`' : c == 0xa9 ? 127 : c == '`' || c == 127 ? 0 : c;
    if (k == Qt::Key_Escape) {
        caret.reset();
    } else if (ARROWS.contains(k)) {
        const int to = (at(*caret + ARROWS[k]) + SIZE) % SIZE;
        caret = QPoint(to % COLS, to / COLS);
    } else if (k == Qt::Key_Home || k == Qt::Key_End) {
        caret = QPoint(k == Qt::Key_Home ? 0 : COLS - 1, y);
    } else if (k == Qt::Key_PageUp || k == Qt::Key_PageDown) {
        caret = QPoint(x, k == Qt::Key_PageUp ? 0 : ROWS - 1);
    } else if (k == Qt::Key_Return || k == Qt::Key_Enter) {
        caret = QPoint(margin, std::min(y + 1, ROWS - 1));
    } else if (k == Qt::Key_Backspace || k == Qt::Key_Delete) {
        const int to = std::max(0, at(*caret) - (k == Qt::Key_Backspace));
        const auto before = state();
        caret = QPoint(to % COLS, to / COLS);
        screen->picture.text[to].clear();
        commit(before);
    } else if (code >= 32 && code < 128) {
        type_codes(std::string(1, code == 32 ? '\0' : char(code)), e->modifiers().testFlag(Qt::AltModifier));
    } else {
        return false;
    }
    refresh();
    return true;
}

// ---- cut and paste

static Attrs emptied(Attrs attrs, const Cells &cells, const QList<Layer> &layers, int with)
{
    for (QPoint p : cells) {                     // with both layers gone, so is BRIGHT
        int a = attrs[at(p)];
        for (Layer l : layers)
            a = set_layer(a, l, with);
        attrs[at(p)] = quint8(layers.size() == 2 ? a & ~BRIGHT : a);
    }
    return attrs;
}

static Text wiped(Text text, const Cells &cells)
{
    for (QPoint p : cells)
        text[at(p)].clear();
    return text;
}

// A copy of attrs with a clip placed on it. layer is where a one-layer clip goes. nothing is a
// colour to leave out, or -1.
static Attrs pasted(Attrs attrs, const Clip &clip, QPoint from, Layer layer, int nothing, bool keep_bright)
{
    for (auto c = clip.cells.begin(); c != clip.cells.end(); ++c) {
        const QPoint p = from + QPoint(c.key().second, c.key().first);
        if (!on_screen(p))
            continue;
        int a = attrs[at(p)];
        bool bright = a & BRIGHT;
        for (Layer l : clip.layers) {
            const int with = layer_colour(*c, l) & 7;
            if (with == nothing)
                continue;
            if (with && !keep_bright)
                bright = *c & BRIGHT;
            a = set_layer(a, clip.layers.size() == 2 ? l : layer, with);
        }
        attrs[at(p)] = quint8(bright && a & 0x3F ? a | BRIGHT : a & ~BRIGHT);
    }
    return attrs;
}

// Esc. A piece that was lifted goes back, and is still selected.
void App::cancel()
{
    const bool lifted = floating && floating->lifted;
    floating.reset();
    if (!lifted)
        selection.reset();
    set_status("");
    refresh();
}

// The selection, after putting down anything lifted from it, or nothing.
const App::Selection *App::chosen()
{
    settle();
    if (!selection)
        set_status("Nothing selected - drag a box with the Select tool (S)");
    return selection ? &*selection : nullptr;
}

// The layers to copy, cut or move, and whether the text goes too. Text is part of the ink. If it
// isn't showing, it is left alone.
std::pair<QList<Layer>, bool> App::working_on(const Screen *s, bool everything) const
{
    const QList<Layer> layers = everything ? QList<Layer>{PAPER, INK} : s->layers();
    return {layers, layers.contains(INK) && s->words};
}

bool App::copy(bool everything)
{
    const Selection *s = chosen();
    if (!s)
        return false;
    const auto [layers, words] = working_on(s->screen, everything);
    clip = Clip(*s->screen, s->cells, layers, words);
    QStringList what;
    for (Layer l : layers)
        what << layer_name(l);
    if (words)
        what << "text";
    set_status(QString("Copied %1: %2").arg(describe(s->cells), what.join(" and ")));
    return true;
}

void App::cut(bool everything)
{
    if (copy(everything))
        remove(everything);
}

// Leave the border colour, and no text.
void App::remove(bool everything)
{
    const Selection *s = chosen();
    if (!s)
        return;
    const auto before = state();
    const auto [layers, words] = working_on(s->screen, everything);
    Picture &p = s->screen->picture;
    p.attrs = emptied(p.attrs, s->cells, layers, p.border);
    if (words)
        p.text = wiped(p.text, s->cells);
    commit(before);
}

// Both layers to the border colour, and no text, inside the selection if there is one.
void App::erase(const QList<QPoint> &cells)
{
    Cells inside;
    for (QPoint p : cells)
        if (on_screen(p) && (!selection || selection->screen != screen || selection->cells.contains(p)))
            inside << p;
    Picture &p = screen->picture;
    p.attrs = emptied(p.attrs, inside, {PAPER, INK}, p.border);
    p.text = wiped(p.text, inside);
}

// Exchange ink and paper.
void App::swap()
{
    const Selection *s = chosen();
    if (!s)
        return;
    const auto before = state();
    for (QPoint p : s->cells) {
        quint8 &a = s->screen->picture.attrs[at(p)];
        a = quint8((a & 0xC0) | (a & 7) << 3 | (a >> 3 & 7));
    }
    commit(before);
}

// Move colours from the layer on show to the other one, and show that. The border colour is left
// behind. Text stays on the ink.
void App::promote(Layer from)
{
    const Selection *s = chosen();
    if (!s)
        return;
    if (s->screen->view != int(from)) {
        set_status(QString("That moves %1, so show the %1 layer first").arg(layer_name(from)));
        return;
    }
    const auto before = state();
    Picture &p = s->screen->picture;
    for (QPoint c : s->cells) {
        const int a = p.attrs[at(c)];
        p.attrs[at(c)] = quint8(set_layer(set_layer(a, from, p.border), other(from), layer_colour(a, from) & 7,
                                          bool(a & BRIGHT)));
    }
    if (s->screen == screen)
        layer = other(from);
    else
        s->screen->view = other(from);
    commit(before);
}

// Copy the selection's colours to the other layer too, and show that. Text stays on the ink, and
// squares keep their BRIGHT.
void App::duplicate()
{
    const Selection *s = chosen();
    if (!s)
        return;
    if (s->screen->view == SHOW_FLASH) {
        set_status("Show the ink or the paper first. This copies it to the other one");
        return;
    }
    const Layer from = Layer(s->screen->view);
    const QString words = QString("Copied the %1 to the %2: %3").arg(layer_name(from), layer_name(other(from)), describe(s->cells));
    const auto before = state();
    for (QPoint p : s->cells) {
        quint8 &a = s->screen->picture.attrs[at(p)];
        a = quint8(set_layer(a, other(from), layer_colour(a, from) & 7));
    }
    if (s->screen == screen)
        layer = other(from);
    else
        s->screen->view = other(from);
    commit(before);
    set_status(words);
}

static Cells everywhere()
{
    const QList<QPoint> all = rect_cells({0, 0}, {COLS - 1, ROWS - 1}, true);
    return Cells(all.begin(), all.end());
}

void App::clear()
{
    settle();
    if (!ask::sure(this, "Clear the whole picture? Are you sure?", true))
        return;
    const auto before = state();
    Picture &p = screen->picture;
    p.attrs = emptied(p.attrs, everywhere(), {PAPER, INK}, p.border);
    p.text = no_text();
    selection.reset();
    caret.reset();
    commit(before);
}

// The screen under the mouse, or the main one, and where the mouse is on it.
std::pair<Screen *, QPoint> App::under_mouse() const
{
    const QPoint p = QCursor::pos();
    QWidget *under = QApplication::widgetAt(p);
    Screen *s = screen;
    for (Screen *c : clips)
        if (c == under)
            s = c;
    return {s, s->mapFromGlobal(p)};
}

void App::paste()
{
    settle();
    if (!clip) {
        set_status("Nothing to paste yet");
        return;
    }
    selection.reset();
    caret.reset();
    const auto [s, p] = under_mouse();
    floating = Piece{*clip, s, {}, {0, 0}, {0, 0}, {0, 0}, false, false, {}};
    follow(s, p, false);
    set_status("Click or Return to place it. With Shift, leave out the border colour. Arrows move it, Esc cancels");
}

// Centre the piece on the mouse, keeping part of it on the screen. Only when the mouse reaches
// another square, so that it doesn't undo what the arrow keys did.
void App::follow(Screen *s, QPoint p, bool see_through)
{
    Piece &piece = *floating;
    const QPoint c = s->cell_at(p);
    const QPoint to(std::min(std::max(c.x(), 0), COLS - 1) - piece.clip.w / 2,
                    std::min(std::max(c.y(), 0), ROWS - 1) - piece.clip.h / 2);
    const std::pair<Screen *, QPoint> mouse{s, to};
    if (piece.mouse == mouse && see_through == piece.see_through)
        return;
    if (piece.mouse != mouse) {
        const QPoint apart = piece.words_at - piece.at;
        piece.screen = s;
        piece.at = to;
        piece.words_at = to + apart;
        piece.mouse = mouse;
    }
    piece.see_through = see_through;
    refresh();
}

// An arrow key: move what is selected, or being pasted, or only its colours or its text.
void App::nudge(QPoint by, bool colours_only, bool text_only)
{
    Clip what;
    if (floating) {
        what = floating->clip;
    } else {
        const auto [layers, words] = working_on(selection->screen);
        what = Clip(*selection->screen, selection->cells, layers, words);
    }
    if (((colours_only || text_only) && what.layers == QList<Layer>{PAPER}) || (text_only && !what.words)) {
        set_status(text_only ? "There is no text here to move" : "Ctrl is for moving ink without its text");
        return;
    }
    if (!floating) {
        int x = COLS, y = ROWS;
        for (QPoint p : selection->cells) {
            x = std::min(x, p.x());
            y = std::min(y, p.y());
        }
        const QPoint home(x, y);
        floating = Piece{what, selection->screen, selection->cells, home, home, home, false, false, {}};
        set_status("Return places it. With Shift, leave out the border colour. Esc puts it back");
    }
    auto moved = [&](QPoint p) {
        return QPoint(std::min(std::max(p.x() + by.x(), 1 - what.w), COLS - 1),
                      std::min(std::max(p.y() + by.y(), 1 - what.h), ROWS - 1));
    };
    floating->text_last = text_only;
    if (!text_only)
        floating->at = moved(floating->at);
    if (!colours_only)
        floating->words_at = moved(floating->words_at);
    refresh();
}

// A screen's squares and text, including any piece still being placed on it.
std::pair<Attrs, Text> App::with_floating(Screen *s) const
{
    Attrs attrs = s->picture.attrs;
    Text text = s->picture.text;
    if (!floating || floating->screen != s)
        return {attrs, text};
    const Piece &piece = *floating;
    const Clip &c = piece.clip;
    if (!piece.lifted || piece.at != piece.home) {
        if (piece.lifted)
            attrs = emptied(attrs, *piece.lifted, c.layers, s->picture.border);
        attrs = pasted(attrs, c, piece.at, s->view == SHOW_FLASH ? c.layers.first() : Layer(s->view),
                       piece.see_through ? c.border : -1, keep);
    }
    if (c.words && !(piece.lifted && piece.words_at == piece.home)) {
        if (piece.lifted)
            text = wiped(text, *piece.lifted);
        for (auto t = c.text.begin(); t != c.text.end(); ++t) {
            const QPoint p = piece.words_at + QPoint(t.key().second, t.key().first);
            if (on_screen(p) && (!t->empty() || !piece.see_through))
                text[at(p)] = *t;
        }
    }
    return {attrs, text};
}

// Put down the piece, and select it where it lands. If its colours and text went different ways,
// that means whichever moved last.
void App::place(bool see_through, bool and_select)
{
    floating->see_through = see_through;
    const auto before = state();
    const Piece piece = *floating;
    std::tie(piece.screen->picture.attrs, piece.screen->picture.text) = with_floating(piece.screen);
    for (const std::string &square : piece.clip.text)
        if (!square.empty())
            piece.screen->words = true;
    floating.reset();
    Cells cells;
    for (auto c = piece.clip.cells.begin(); c != piece.clip.cells.end(); ++c) {
        const QPoint p = (piece.text_last ? piece.words_at : piece.at) + QPoint(c.key().second, c.key().first);
        if (on_screen(p))
            cells << p;
    }
    selection.reset();
    if (and_select && !cells.isEmpty())
        selection = Selection{piece.screen, cells};
    set_status("");
    commit(before);
}

// Put down anything lifted by the arrow keys, before doing something else.
void App::settle()
{
    if (floating && floating->lifted)
        place();
}

void App::stretch(QPoint to)
{
    Screen *s = band->screen;
    const QRect r(QPoint(std::min(band->from.x(), to.x()), std::min(band->from.y(), to.y())),
                  QPoint(std::max(band->from.x(), to.x()), std::max(band->from.y(), to.y())));
    s->rubber(&r);
    const QPoint a = s->cell_at(r.topLeft()), b = s->cell_at(r.bottomRight());
    Cells cells;
    for (int y = std::max(a.y(), 0); y <= std::min(b.y(), ROWS - 1); ++y)
        for (int x = std::max(a.x(), 0); x <= std::min(b.x(), COLS - 1); ++x)
            cells << QPoint(x, y);
    select(s, band->remove ? band->already - cells : band->already + cells);
}

void App::select(Screen *s, const Cells &cells)
{
    selection.reset();
    if (!cells.isEmpty()) {
        selection = Selection{s, cells};
        caret.reset();                           // the arrow keys are for this now
    }
    draw_outlines();
    set_status(cells.isEmpty() ? "" : "Selected " + describe(cells));
}

void App::select_all()
{
    settle();
    Screen *s = selection ? selection->screen : under_mouse().first;
    floating.reset();
    select(s, everywhere());
}

QString App::describe(const Cells &cells)
{
    int x0 = COLS, y0 = ROWS, x1 = 0, y1 = 0;
    for (QPoint p : cells) {
        x0 = std::min(x0, p.x());
        y0 = std::min(y0, p.y());
        x1 = std::max(x1, p.x());
        y1 = std::max(y1, p.y());
    }
    const int w = x1 - x0 + 1, h = y1 - y0 + 1;
    return cells.size() == w * h ? QString("%1 x %2").arg(w).arg(h) : QString("%1 squares").arg(cells.size());
}

// ---------------------------------------------------------------- mouse

void App::press(Screen *s, const Mouse &m, bool diagonal, bool twice)
{
    if (drag || band)
        return;
    finish_name();
    activateWindow();                            // from the name box or the Text window
    body->setFocus();
    if (floating) {
        if (m.button == 3) {
            cancel();
        } else if (floating->lifted) {
            place(m.shift);
        } else {
            follow(s, m.at, m.shift);
            place(m.shift, false);
        }
        return;
    }
    const QPoint p = s->cell_at(m.at);
    // clipboards can't be drawn on, so dragging there always selects
    if (tool == "Select" || s != screen) {
        // with Ctrl, add to what is selected, or start on part of it to take some away
        const Cells already = m.ctrl && selection && selection->screen == s ? selection->cells : Cells();
        if (m.button == 1 && m.shift) {
            select(s, on_screen(p) ? already + connected(s->picture.attrs, s->layers(), p, diagonal) : already);
        } else if (m.button == 1) {
            band = Band{s, m.at, already, already.contains(p)};
            stretch(m.at);
        }
        return;
    }
    if (flashing() || !on_screen(p))
        return;
    auto before = state();
    const bool here = selection && selection->screen == screen;
    const bool inside = here && selection->cells.contains(p);
    if (tool == "Fill") {
        if (!here || inside) {
            const Cells all = here ? selection->cells : connected(s->picture.attrs, s->layers(), p);
            paint(QList<QPoint>(all.begin(), all.end()), m.button, m.ctrl, (*before)[0].picture.attrs);
            commit(before);
        }
        return;
    }
    if (tool == "Eraser" && twice && inside) {
        // the first click has erased a square: make it all one step to undo
        if (!undo_stack.isEmpty() && undo_stack.last() == clicked)
            before = undo_stack.takeLast();
        erase(QList<QPoint>(selection->cells.begin(), selection->cells.end()));
        commit(before);
        return;
    }
    if (tool != "Eraser")
        selection.reset();
    drag = Drag{p, p, before, m.button, m.ctrl};
    move_on(s, m);
}

void App::move_on(Screen *s, const Mouse &m)
{
    if (band)
        stretch(m.at);
    if (band || !drag) {
        s->show_cross(s->cell_at(m.at));
        return;
    }
    dragged = {s, m};
    QPoint here = s->cell_at(m.at);
    const QPoint held(std::min(std::max(here.x(), 0), COLS - 1), std::min(std::max(here.y(), 0), ROWS - 1));
    if (tool == "Text") {
        if (drag->button == 1) {
            caret = held;
            margin = held.x();
            printed.reset();
        } else {
            for (QPoint p : line_cells(drag->last, held))
                s->picture.text[at(p)].clear();
        }
        drag->last = held;
        refresh();
        return;
    }
    if (tool == "Eraser") {
        erase(line_cells(drag->last, here));
        drag->last = here;
        refresh();
        return;
    }
    const Attrs original = (*drag->before)[0].picture.attrs;
    QList<QPoint> cells;
    if (tool == "Pencil" || tool == "Replace") {
        cells = line_cells(drag->last, here);
    } else {                                     // rubber-band shapes: redraw from scratch
        s->picture.attrs = original;
        here = held;
        cells = tool == "Line" ? line_cells(drag->start, here)
              : tool == "Rectangle" ? rect_cells(drag->start, here, m.shift) : ellipse_cells(drag->start, here, m.shift);
        shape = cells;
    }
    paint(cells, drag->button, drag->flip, original);
    drag->last = here;
    refresh();
    hover(s, m);
}

void App::release(const Mouse &m)
{
    if (band && m.button == 1) {
        band->screen->rubber(nullptr);
        band.reset();
    }
    if (drag && m.button == drag->button) {
        clicked = drag->before;
        drag.reset();
        commit(clicked);
        if (!shape.isEmpty()) {
            select(screen, Cells(shape.begin(), shape.end()));
            drawn = {clicked, chosen_by()};
            shape.clear();
        }
    }
}

void App::hover(Screen *s, const Mouse &m)
{
    const QPoint p = s->cell_at(m.at);
    s->show_cross(p);
    if (floating) {
        if (!floating->lifted)
            follow(s, m.at, m.shift);
    } else if (s->view == SHOW_FLASH) {
        return;
    } else if (on_screen(p)) {
        show_place(p, s->picture.attrs[at(p)]);
    } else {
        set_status("");
    }
}

// ---------------------------------------------------------------- keyboard

// Which number-row key was pressed, whatever Shift turned it into, or -1.
static int digit_key(const QKeyEvent *e)
{
#ifdef Q_OS_WIN
    const int code = int(e->nativeVirtualKey());
    return code >= 48 && code <= 57 ? code - 48 : -1;
#else
    const int code = int(e->nativeScanCode());   // X11
    if (code >= 10 && code <= 19)
        return (code - 9) % 10;
    return e->key() >= Qt::Key_0 && e->key() <= Qt::Key_9 ? e->key() - Qt::Key_0 : -1;
#endif
}

// Shift can fill or empty a shape without moving the mouse.
void App::key_up(QKeyEvent *e)
{
    if (e->key() == Qt::Key_Shift && !e->isAutoRepeat() && drag && (tool == "Rectangle" || tool == "Circle")) {
        dragged.second.shift = false;
        move_on(dragged.first, dragged.second);
    }
}

void App::key(QKeyEvent *e)
{
    const int k = e->key();
    const bool shift = e->modifiers().testFlag(Qt::ShiftModifier), ctrl = e->modifiers().testFlag(Qt::ControlModifier);
    if (k == Qt::Key_Shift && !e->isAutoRepeat() && drag && (tool == "Rectangle" || tool == "Circle")) {
        dragged.second.shift = true;
        move_on(dragged.first, dragged.second);
    }
    if (drag || band || k == Qt::Key_Shift || k == Qt::Key_Control || k == Qt::Key_Alt || k == Qt::Key_AltGr || k == Qt::Key_CapsLock)
        return;
    const bool enter = k == Qt::Key_Return || k == Qt::Key_Enter, escape = k == Qt::Key_Escape;
    if (ARROWS.contains(k) && (floating || selection)) {
        nudge(ARROWS[k], ctrl, shift && !ctrl);
        return;
    }
    if (enter && floating) {
        place(shift);
        return;
    }
    if (escape && (floating || selection)) {
        cancel();
        return;
    }
    settle();
    const int digit = digit_key(e);
    if (ctrl) {
        switch (k) {
        case Qt::Key_N: new_picture(); break;
        case Qt::Key_O: open(); break;
        case Qt::Key_E: export_files(); break;
        case Qt::Key_S: save(shift); break;
        case Qt::Key_A: select_all(); break;
        case Qt::Key_T: screen->words = !screen->words; refresh(); break;
        case Qt::Key_Z: undo(); break;
        case Qt::Key_Y: redo(); break;
        case Qt::Key_V: paste(); break;
        case Qt::Key_X: cut(shift); break;
        case Qt::Key_C: copy(shift); break;
        case Qt::Key_D: duplicate(); break;
        default:
            if (digit >= 0 && digit < 8) {
                const auto before = state();
                screen->picture.border = digit;
                commit(before);
            }
        }
        return;
    }
    if (caret && !flashing() && type_key(e))
        return;
    auto key_colour = [this](int button, int to) {           // the same again swaps its brightness
        const int now = colours[button];
        colours[button] = (now & 7) == to ? now ^ 8 : (now & 8) | to;
    };
    const QString typed = e->text();
    if (k == Qt::Key_F1) {
        help();
    } else if (k == Qt::Key_Delete) {
        remove();
    } else if (k == Qt::Key_W) {
        swap();
    } else if (k == Qt::Key_PageUp || k == Qt::Key_PageDown) {
        promote(k == Qt::Key_PageUp ? PAPER : INK);
    } else if (k == Qt::Key_F11 || (escape && isFullScreen() && !flashing())) {
        toggle_fullscreen();
    } else if (k == Qt::Key_V || (escape && flashing())) {
        toggle_flash();
    } else if (typed.size() == 1 && typed[0] >= '0' && typed[0] <= '7') {
        key_colour(1, typed[0].digitValue());
    } else if (shift && digit >= 0 && digit < 8) {
        key_colour(3, digit);
    } else if (k == Qt::Key_P || k == Qt::Key_I) {
        layer = k == Qt::Key_P ? PAPER : INK;
    } else if (k == Qt::Key_B) {
        keep = !keep;
    } else if (k == Qt::Key_H) {
        screen->ghosts() = !screen->ghosts();
    } else {
        for (const auto &t : TOOLS)
            if (k == t.key) {
                set_tool(t.name);
                return;                          // it has its own message in the status bar
            }
    }
    refresh();
}

bool App::eventFilter(QObject *o, QEvent *e)
{
    if (e->type() == QEvent::Enter) {
        if (said != TIP)
            was = said == MESSAGE ? status_bar->text() : "";
        say(o->property("tip").toString(), TIP);
    } else if (e->type() == QEvent::Leave && said == TIP) {
        set_status(was);
    }
    if (o != name_box || e->type() != QEvent::KeyPress)
        return QMainWindow::eventFilter(o, e);
    auto *press = static_cast<QKeyEvent *>(e);
    const int k = press->key();
    const bool ctrl = press->modifiers().testFlag(Qt::ControlModifier);
    const bool ours = ctrl && (k == Qt::Key_N || k == Qt::Key_O || k == Qt::Key_S || k == Qt::Key_E);
    if (ours || k == Qt::Key_Return || k == Qt::Key_Enter || k == Qt::Key_Escape || k == Qt::Key_F11) {
        finish_name();
        body->setFocus();
        if (ours)
            key(press);
        return true;
    }
    return false;
}

// ---------------------------------------------------------------- files

// Offer to save a clipboard, or the main picture, if it needs it. False to leave it.
bool App::safe_to_discard(int n)
{
    const Screen *s = n < 0 ? screen : clips[n];
    if (!s->unsaved())
        return true;
    QString name = s->picture.name.isEmpty() ? "untitled" : s->picture.name;
    if (n >= 0)
        name = QString("clipboard %1 (%2)").arg(n + 1).arg(name);
    const int answer = ask::save_changes(this, "Save changes to " + name + "?");
    return answer == ask::YES ? n < 0 ? save() : save_clip(n) : answer == ask::NO;
}

// Replace the picture. The clipboards are left alone.
void App::load_picture(const Loaded &l)
{
    undo_stack.clear();
    redo_stack.clear();
    selection.reset();
    floating.reset();
    caret.reset();
    renaming.reset();
    screen->put(l);
    refresh();
}

void App::new_picture()
{
    if (safe_to_discard())
        load_picture({});
}

// Choose and read a .bin, .tap or .tzx. A tape with no obvious picture opens the browser, and
// browse always does.
std::optional<std::pair<Loaded, QString>> App::ask_picture(bool browse)
{
    const QString path = ask::open(this, folder, browse ? "Tapes (*.tap *.tzx)"
                                                        : "Pictures (*.bin *.tap *.tzx);;All files (*.*)");
    if (path.isEmpty())
        return {};
    const QString name = QFileInfo(path).fileName();
    QList<Block> blocks;
    QString why = "Pick a block, then move the slider to find a picture.";
    std::pair<Picture, int> found;
    try {
        if (!browse && !is_tape(path))
            return opened(path, read_bin(path), "Opened " + name);
        blocks = read_tape(path);
        try {
            found = find_picture(blocks);
        } catch (const NoPicture &e) {
            browse = true;
            why = e.text() + " " + why;
        }
    } catch (const FileError &e) {
        ask::error(this, e.text());
        return {};
    }
    if (browse) {
        TapeBrowser window(this, name, blocks, why);
        window.run();
        if (!window.result)
            return {};
        return opened(path, window.result->first, QString("Loaded %1, %2").arg(name, window.result->second));
    }
    QString words = "Opened " + name;
    if (found.second > 1)
        words += QString(" - it holds %1 pictures, this is the best match").arg(found.second);
    return opened(path, found.first, words);
}

// The name in the steg comes first, then the file's.
std::pair<Loaded, QString> App::opened(const QString &path, Picture p, const QString &message)
{
    folder = QFileInfo(path).path();
    p.text = respaced(p.text);
    if (p.name.isEmpty())
        p.name = clean_name(picture_name(path));
    const bool ours = path.endsWith(".bin", Qt::CaseInsensitive) && split_name(path).second < 0;
    return {{p, std::make_shared<Document>(Document{p, ours ? path : ""})}, message};
}

void App::open(bool browse)
{
    if (!safe_to_discard())
        return;
    if (const auto found = ask_picture(browse)) {
        load_picture(found->first);
        set_status(found->second);
    }
}

bool App::write(const QString &path, const Bytes &data)
{
    QFile f(path);
    if (!f.open(QIODevice::WriteOnly) || f.write(data) != data.size() || !f.flush()) {
        ask::error(this, QString("%1: '%2'").arg(f.errorString(), path));
        return false;
    }
    folder = QFileInfo(path).path();
    set_status("Saved " + QFileInfo(path).fileName());
    return true;
}

// Save a screen to its own file, or ask for one. name is what to call it if it has no name of its
// own. Returns whether it did.
bool App::write_bin(Screen *s, const QString &name, bool ask_where)
{
    Picture p = s->picture;
    QString path = s->document->path;
    if (s->overflows()) {
        if (!ask::go_on(this, QString("Steg overflow. %1.").arg(LOST)))
            return false;
        p.text = trimmed(p.attrs, p.text);
    }
    try {
        need_solid(p.attrs, SPARE);
    } catch (const NoRoom &e) {
        ask::error(this, e.text() + "\n\nExporting a .gif still works.");
        return false;
    }
    if (ask_where) {
        const QString typed = ask::save(this, folder, (p.name.isEmpty() ? name : p.name) + ".bin",
                                        "Attribute files (*.bin)");
        if (typed.isEmpty())
            return false;
        path = split_name(typed).first + ".bin";             // always that, whatever ending was typed
        // the dialog only asked about overwriting the name as typed
        if (path != typed && QFileInfo::exists(path)
            && !ask::sure(this, QFileInfo(path).fileName() + " already exists. Replace it?"))
            return false;
    }
    if (p.name.isEmpty())
        p.name = clean_name(QFileInfo(path).fileName().chopped(4));
    p.version = VERSION;
    if (!write(path, ::hide(p)))
        return false;
    s->picture.name = p.name;
    s->picture.version = VERSION;
    s->document->path = path;
    s->document->saved = p;                      // not the same as the screen, if some text was lost
    return true;
}

// Back to the same file. The first time, or if ask, or if the picture has another name now, choose
// one.
bool App::save(bool ask_where)
{
    finish_name();
    settle();
    const Document &home = *screen->document;
    const bool done = write_bin(screen, "untitled", ask_where || home.path.isEmpty()
                                                        || screen->picture.name != home.saved.name);
    refresh();
    return done;
}

bool App::save_clip(int n)
{
    settle();
    const bool done = write_bin(clips[n], QString("clip%1").arg(n + 1), true);
    refresh();
    return done;
}

// Write some files, after asking about any that exist. asked is one that the save dialog has
// already asked about.
bool App::write_set(const QList<QPair<QString, Bytes>> &files, QWidget *parent, const QString &asked)
{
    QStringList there, names;
    bool needs = false;
    for (const auto &[path, data] : files) {
        names << QFileInfo(path).fileName();
        if (path != asked && QFileInfo::exists(path))
            there << names.last();
        needs |= tap_name(data) == input_name();
    }
    if (!there.isEmpty() && !ask::sure(parent, "Replace these?\n\n" + there.join('\n')))
        return false;
    for (const auto &[path, data] : files)
        if (!write(path, data))
            return false;
    // a demo's own name tells people to read this, so it goes with the tape
    const QString note = QFileInfo(files.first().first).path() + "/INPUT.txt";
    if (needs && !QFileInfo::exists(note))
        write(note, resource("INPUT.txt"));
    set_status("Saved " + names.join(", "));
    return true;
}

// The window of this kind, opened if it isn't already, and brought to the front.
template <typename T> T *App::window(QPointer<QWidget> &kept)
{
    if (!kept)
        kept = new T(this);
    kept->setWindowState(kept->windowState() & ~Qt::WindowMinimized);
    kept->show();
    kept->raise();
    kept->activateWindow();
    return static_cast<T *>(kept.data());
}

void App::export_files()
{
    finish_name();
    settle();
    (new ExportWindow(this))->show();
}

void App::merge() { (new MergeWindow(this))->show(); }
void App::help() { window<HelpWindow>(help_window); }

void App::peek()
{
    finish_name();
    settle();
    window<PeekWindow>(peek_window);
}

void App::closeEvent(QCloseEvent *e)
{
    const bool kept = clips[0]->unsaved() || clips[1]->unsaved() || clips[2]->unsaved();
    if (safe_to_discard() && (!kept || choose(this, "Unsaved Data in Clipboards", {"Stay", "Exit"}) == 1))
        QApplication::quit();
    else
        e->ignore();
}
