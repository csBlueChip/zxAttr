#include "others.h"
#include <QApplication>
#include <QCloseEvent>
#include <QDir>
#include <QDoubleValidator>
#include <QEventLoop>
#include <QFileInfo>
#include <QGridLayout>
#include <QHeaderView>
#include <QPainter>
#include <QRegularExpression>
#include <QScreen>
#include <QScrollBar>
#include <QStyledItemDelegate>
#include <QTextEdit>
#include <QTreeWidget>
#include <cmath>

// Belongs to the main window, with only a close button, and can't be resized
constexpr Qt::WindowFlags ATTACHED = Qt::Window | Qt::CustomizeWindowHint | Qt::WindowTitleHint
    | Qt::WindowSystemMenuHint | Qt::WindowCloseButtonHint | Qt::MSWindowsFixedSizeDialogHint;

static void paint_it(QWidget *w, const QColor &c)
{
    QPalette p = w->palette();
    p.setColor(QPalette::Window, c);
    w->setPalette(p);
    w->setAutoFillBackground(true);
}

static QBoxLayout *line_up(QWidget *parent, QBoxLayout::Direction way = QBoxLayout::LeftToRight, int x = 0, int y = 0)
{
    auto *l = new QBoxLayout(way, parent);
    l->setContentsMargins(x, y, x, y);
    l->setSpacing(0);
    return l;
}

static Box *label(QWidget *parent, const QFont *font, const QString &words, const QColor &fore = FG)
{
    auto *b = new Box(parent, Box::Label, font, words);
    b->fore = fore;
    b->anchor = Qt::AlignLeft | Qt::AlignVCenter;
    return b;
}

static Box *button(QWidget *parent, const QFont *font, const QString &words, int wide, const QColor &back,
                   std::function<void()> what)
{
    auto *b = new Box(parent, Box::Button, font, words);
    b->wide = wide;
    b->pady = 4;
    b->back = back;
    b->fore = Qt::white;
    b->clicked = std::move(what);
    return b;
}

// Only an image, drawn from a corner
class Picture_view : public QWidget {
public:
    Picture_view(QWidget *parent, const QImage *i, const QSize &size, bool grid = false)
        : QWidget(parent), lined(grid), image(i) { setFixedSize(size); }
    bool lined;
protected:
    void paintEvent(QPaintEvent *) override
    {
        QPainter p(this);
        p.fillRect(rect(), Qt::black);
        if (!image->isNull())
            p.drawImage(0, 0, *image);
        for (int i = 0; lined && i <= width(); i += 16) {
            p.fillRect(i, 0, 1, height(), GRID);
            p.fillRect(0, i, width(), 1, GRID);
        }
    }
private:
    const QImage *image;
};

// A list with columns: every row 20 pixels high, and the chosen one in Windows' own colour
class Rows : public QStyledItemDelegate {
public:
    using QStyledItemDelegate::QStyledItemDelegate;
    QSize sizeHint(const QStyleOptionViewItem &, const QModelIndex &) const override { return {10, 20}; }
    void paint(QPainter *p, const QStyleOptionViewItem &o, const QModelIndex &i) const override
    {
        const bool chosen = o.state & QStyle::State_Selected;
        p->fillRect(o.rect, chosen ? o.palette.color(QPalette::Active, QPalette::Highlight) : QColor(Qt::white));
        p->setPen(chosen ? o.palette.color(QPalette::Active, QPalette::HighlightedText) : QColor(Qt::black));
        const QString words = i.data().toString();
        const Line size = line_of(o.font);
        const QRect r = o.rect.adjusted(4, 0, -4, 0);
        const bool left = Qt::Alignment(i.data(Qt::TextAlignmentRole).toInt()) & Qt::AlignLeft;
        QString fits = words;
        for (int n = int(words.size()); n && width_of(o.font, fits) > r.width(); )
            fits = words.left(--n) + "...";
        write(*p, o.font, left ? r.x() : r.right() + 1 - width_of(o.font, fits),
              r.y() + (r.height() - size.height) / 2 + size.ascent, fits);
    }
    bool editorEvent(QEvent *, QAbstractItemModel *, const QStyleOptionViewItem &, const QModelIndex &) override
    { return false; }
};

static QTreeWidget *list(QWidget *parent, const QFont &font, const QList<std::tuple<QString, int, bool>> &columns, int rows)
{
    auto *t = new QTreeWidget(parent);
    QFont f = font;
    f.setPixelSize(13);
    t->setFont(f);
    t->header()->setFont(f);
    QPalette p = t->palette();
    p.setColor(QPalette::Base, Qt::white);
    p.setColor(QPalette::Text, Qt::black);
    chosen_colours(p);
    t->setPalette(p);
    t->setRootIsDecorated(false);
    t->setIndentation(0);
    t->setAllColumnsShowFocus(true);
    t->setUniformRowHeights(true);
    t->setItemDelegate(new Rows(t));
    t->setEditTriggers(QAbstractItemView::NoEditTriggers);
    t->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    t->setVerticalScrollBarPolicy(Qt::ScrollBarAlwaysOn);
    t->setSelectionMode(QAbstractItemView::SingleSelection);
    t->setColumnCount(int(columns.size()));
    t->header()->setStretchLastSection(false);
    t->header()->setSectionResizeMode(QHeaderView::Interactive);
    t->header()->setSectionsMovable(false);
    t->header()->setMinimumSectionSize(10);
    int all = 0;
    for (int c = 0; c < columns.size(); ++c) {
        const auto &[name, width, left] = columns[c];
        t->headerItem()->setText(c, name);
        t->headerItem()->setTextAlignment(c, Qt::AlignCenter);
        t->setColumnWidth(c, width);
        all += width;
    }
    t->setFixedWidth(all + 2 + 17);
    t->setMinimumHeight(20 * rows + 26);
    return t;
}

static QTreeWidgetItem *add_row(QTreeWidget *t, const QStringList &words, const QList<int> &left)
{
    auto *item = new QTreeWidgetItem(t, words);
    for (int c = 0; c < words.size(); ++c)
        item->setTextAlignment(c, (left.contains(c) ? Qt::AlignLeft : Qt::AlignRight) | Qt::AlignVCenter);
    return item;
}

static int chosen_row(const QTreeWidget *t) { return t->indexOfTopLevelItem(t->currentItem()); }

// ---------------------------------------------------------------- small windows

Popup::Popup(QWidget *w, const QFont *f, const QString &t, const QStringList &l)
    : QObject(w), face(f), title(t), lines(l)
{
    w->installEventFilter(this);
    timer.setSingleShot(true);
    connect(&timer, &QTimer::timeout, this, [this] { show(); });
}

bool Popup::eventFilter(QObject *, QEvent *e)
{
    switch (e->type()) {
    case QEvent::Enter:
        delete window;
        timer.start(500);
        break;
    case QEvent::Leave:
    case QEvent::Hide:
    case QEvent::MouseButtonPress:
    case QEvent::MouseButtonDblClick:
        delete window;
        timer.stop();
        break;
    default:
        break;
    }
    return false;
}

void Popup::show()
{
    auto *w = new QWidget(static_cast<QWidget *>(parent()), Qt::ToolTip | Qt::FramelessWindowHint);
    window = w;
    w->setAttribute(Qt::WA_ShowWithoutActivating);
    w->setAttribute(Qt::WA_TransparentForMouseEvents);
    paint_it(w, GREY);
    auto *inside = new Box(w);
    inside->back = DARK;
    line_up(w, QBoxLayout::LeftToRight, 1, 1)->addWidget(inside);
    auto *all = line_up(inside, QBoxLayout::TopToBottom, 8, 5);
    for (const QString &line : QStringList{title} + lines) {
        Box *b = label(inside, face, line, all->count() ? FG : YELLOW);
        b->back = DARK;
        b->padx = b->pady = b->border = 0;
        all->addWidget(b, 0, Qt::AlignLeft);
    }
    const QSize size = w->layout()->sizeHint();
    const QPoint p = QCursor::pos();
    const QScreen *on = QGuiApplication::screenAt(p);
    const int end = (on ? on : QGuiApplication::primaryScreen())->geometry().bottom() + 1;
    const bool below = p.y() + 20 + size.height() <= end;
    w->setGeometry(QRect(p + QPoint(14, below ? 20 : -10 - size.height()), size));
    w->show();
}

namespace {
class Question : public QWidget {
public:
    Question(App *app, const QString &question, const QStringList &answers) : QWidget(app, ATTACHED)
    {
        setWindowTitle("zxattr");
        setWindowModality(Qt::ApplicationModal);
        paint_it(this, BG);
        font.setPixelSize(QFontInfo(font).pixelSize());          // Windows' own, whatever size that is
        font.setKerning(false);
        auto *all = line_up(this, QBoxLayout::TopToBottom, 24, 16);
        all->setSizeConstraint(QLayout::SetFixedSize);
        all->addSpacing(4);
        all->addWidget(label(this, &font, question), 0, Qt::AlignHCenter);
        all->addSpacing(16);
        auto *row = new Box(this);
        auto *line = line_up(row);
        all->addWidget(row, 0, Qt::AlignHCenter);
        for (int n = 0; n < answers.size(); ++n) {
            line->addSpacing(6);
            buttons << button(row, &font, answers[n], 11, n ? BUTTON : BLUE, [this, n] { pick(n); });
            line->addWidget(buttons[n]);
            line->addSpacing(6);
        }
        buttons[0]->chief = true;
        focus(0);
        const QSize size = all->sizeHint();
        const QWidget *main = app->centralWidget();
        move(main->mapToGlobal(QPoint((main->width() - size.width()) / 2, (main->height() - size.height()) / 3)));
    }
    int ask()
    {
        show();
        loop.exec();
        return picked;
    }
protected:
    void keyPressEvent(QKeyEvent *e) override
    {
        const int k = e->key(), all = int(buttons.size());
        if (k == Qt::Key_Left || k == Qt::Key_Backtab)
            focus((at + all - 1) % all);
        else if (k == Qt::Key_Right || k == Qt::Key_Tab)
            focus((at + 1) % all);
        else if (k == Qt::Key_Return || k == Qt::Key_Enter || k == Qt::Key_Space)
            pick(at);
        else if (k == Qt::Key_Escape)
            pick(0);
    }
    bool focusNextPrevChild(bool) override { return false; }
    void closeEvent(QCloseEvent *) override { loop.quit(); }
private:
    void focus(int n)
    {
        at = n;
        for (int i = 0; i < buttons.size(); ++i) {
            buttons[i]->ready = i == n;
            buttons[i]->update();
        }
    }
    void pick(int n)
    {
        picked = n;
        close();
    }
    QFont font = QApplication::font();
    QList<Box *> buttons;
    QEventLoop loop;
    int picked = 0, at = 0;
};
} // namespace

int choose(App *app, const QString &question, const QStringList &answers)
{
    if (ask::tester)
        return ask::tester("choose", question).toInt();
    return Question(app, question, answers).ask();
}

// ---------------------------------------------------------------- the Text window

constexpr int GLYPH = 24;
static const int BLOCKS[] = {139, 131, 135, 138, 143, 133, 142, 140, 141, 132, 140, 136, 137, 128, 134, 129, 131, 130};

Palette::Palette(App *a) : QWidget(a, ATTACHED), app(a)
{
    setWindowTitle("Text");
    auto *all = line_up(this, QBoxLayout::TopToBottom, 10, 8);
    all->setSizeConstraint(QLayout::SetFixedSize);
    // the keypad, a gap, and the block graphics
    for (int n = 0; n < 96; ++n)
        codes[{n % 16, n / 16}] = 32 + n;
    for (int n = 0; n < 18; ++n)
        codes[{17 + n % 3, n / 3}] = BLOCKS[n];
    sheet = QImage(20 * GLYPH, 6 * GLYPH, QImage::Format_RGB32);
    sheet.fill(Qt::black);
    QPainter(&sheet).fillRect(16 * GLYPH, 0, GLYPH, 6 * GLYPH, BG);
    for (auto i = codes.begin(); i != codes.end(); ++i)
        draw_glyph(sheet, i.key().first * GLYPH + 4, i.key().second * GLYPH + 4, std::string(1, char(*i)), 16, FG.rgb(), BG.rgb());
    canvas = new QWidget(this);
    canvas->setFixedSize(sheet.size());
    canvas->setMouseTracking(true);
    canvas->installEventFilter(this);
    all->addWidget(canvas, 0, Qt::AlignLeft);
    all->addSpacing(8);
    auto *words = new Box(this);
    auto *grid = new QGridLayout(words);
    grid->setContentsMargins(1, 1, 1, 1);
    grid->setSpacing(2);
    all->addWidget(words);
    all->addSpacing(8);
    hint = label(this, &app->palette_face, "", YELLOW);
    QStringList sorted = keywords();
    sorted.sort();
    for (int n = 0; n < sorted.size(); ++n) {
        const QString word = sorted[n];
        auto *b = new Box(words, Box::Label, &app->palette_face, word);
        b->back = BUTTON;
        b->pressed = [this, word](QMouseEvent *e) {
            if (e->button() == Qt::LeftButton)
                app->type_keyword(word, e->modifiers().testFlag(Qt::AltModifier));
        };
        b->entered = [this, word] { describe(word, 165 + int(keywords().indexOf(word))); };
        b->left = [this] { hint->set_text(""); };
        grid->addWidget(b, n / 7, n % 7);
    }
    int widest = 0;
    for (int n = 0; n < sorted.size(); ++n)
        widest = std::max(widest, grid->itemAt(n)->sizeHint().width());
    for (int c = 0; c < 7; ++c)
        grid->setColumnMinimumWidth(c, widest);
    auto *under = new QHBoxLayout;
    under->setSpacing(0);
    under->addWidget(label(this, &app->palette_face, "Keywords only cost 1 CHR$"));
    under->addStretch();
    under->addWidget(hint);
    all->addLayout(under);
    // over the clipboards, and past the edge of the window if there is room on the screen
    const QSize size = all->sizeHint();
    const int x = std::min(app->clips[0]->mapToGlobal(QPoint(0, 0)).x(), app->QWidget::screen()->size().width() - size.width() - 20);
    const int y = app->centralWidget()->mapToGlobal(QPoint(0, app->centralWidget()->height())).y() - size.height() - 60;
    move(std::max(0, x), std::max(0, y));
}

void Palette::keyPressEvent(QKeyEvent *e) { app->key(e); }
void Palette::paintEvent(QPaintEvent *) { QPainter(this).fillRect(rect(), BG); }

void Palette::describe(const QString &words, int code)
{
    hint->set_text(words + QString::asprintf(" : CHR$ %d (0x%02X)", code, code));
}

bool Palette::eventFilter(QObject *, QEvent *e)
{
    if (e->type() == QEvent::Paint) {
        QPainter p(canvas);
        p.drawImage(0, 0, sheet);
        if (over) {
            p.setPen(ACCENT);
            p.drawRect(QRect(*over * GLYPH, QSize(GLYPH - 1, GLYPH - 1)));
        }
        return true;
    }
    auto leave = [this] {
        over.reset();
        hint->set_text("");
        canvas->update();
    };
    const bool moved = e->type() == QEvent::MouseMove;
    if (e->type() == QEvent::Leave) {
        leave();
    } else if (moved || e->type() == QEvent::MouseButtonPress || e->type() == QEvent::MouseButtonDblClick) {
        auto *m = static_cast<QMouseEvent *>(e);
        const QPoint p = m->position().toPoint(), to(p.x() / GLYPH, p.y() / GLYPH);
        const int code = canvas->rect().contains(p) ? codes.value({to.x(), to.y()}, 0) : 0;
        const bool space = code == 32 || code == 128;
        if (!code && moved) {
            leave();
        } else if (code && moved) {
            over = to;
            canvas->update();
            describe(space ? "SPACE" : spelled(Bytes(1, char(code))).first().words, code);
        } else if (code && m->button() == Qt::LeftButton) {
            app->type_codes(std::string(1, space ? '\0' : char(code)), m->modifiers().testFlag(Qt::AltModifier));
        }
    }
    return false;
}

// ---------------------------------------------------------------- previews

Views::Views(Box *parent, App *app, bool with_ghost, Box *hint, std::function<void()> changed)
{
    auto *line = line_up(parent);
    auto add = [&](const char *icon, const QString &tip, std::function<void()> what) {
        auto *b = new Box(parent, Box::Toggle);
        b->back = BUTTON;
        b->wide = app->icons.size + 14;
        b->high = app->icons.size + 8;
        b->set_image(app->icons[icon]);
        b->entered = [hint, tip] { hint->set_text(tip); };
        b->left = [hint] { hint->set_text(""); };
        b->clicked = [what, changed] { what(); changed(); };
        line->addWidget(b);
        line->addSpacing(3);
        all << b;
        return b;
    };
    add("ink", "Show the ink layer", [this] { set_view(SHOW_INK); });
    add("paper", "Show the paper layer", [this] { set_view(SHOW_PAPER); });
    add("flash", "Show both layers, flashing", [this] { set_view(SHOW_FLASH); });
    if (with_ghost) {
        auto *b = add("ghost", "Ghost: show dots of the other layer", [this] { ghost = !ghost; all[3]->set_on(ghost); });
        b->set_on(ghost);
    }
    add("text", "Text: show what is written in the picture", [this] { set_words(!words); });
    set_view(SHOW_PAPER);
    set_words(true);
}

void Views::set_view(int v)
{
    view = v;
    all[0]->set_on(v == SHOW_INK);
    all[1]->set_on(v == SHOW_PAPER);
    all[2]->set_on(v == SHOW_FLASH);
}

void Views::set_words(bool on)
{
    words = on;
    all.last()->set_on(on);
}

Preview::Preview(QWidget *parent, App *app, Source s) : Box(parent), source(std::move(s))
{
    auto *all = line_up(this, QBoxLayout::TopToBottom);
    canvas = new Picture_view(this, &image, {COLS * 8, ROWS * 8});
    all->addWidget(canvas);
    all->addSpacing(6);
    auto *row = new Box(this);
    all->addWidget(row, 0, Qt::AlignLeft);
    all->addSpacing(6);
    hint = label(this, &app->face, "", YELLOW);
    hint->high = 3;
    hint->anchor = Qt::AlignLeft | Qt::AlignTop;
    all->addWidget(hint, 0, Qt::AlignLeft);
    all->addSpacing(6);
    all->addStretch();
    hint->installEventFilter(this);
    views = std::make_unique<Views>(row, app, true, hint, [this] { show_picture(); });
    connect(&timer, &QTimer::timeout, this, [this] { phase = other(phase); show_picture(); });
}

bool Preview::eventFilter(QObject *, QEvent *) { return false; }

void Preview::show_picture()
{
    const bool flashing = views->view == SHOW_FLASH;
    if (flashing && !timer.isActive()) {
        timer.start(even_round(FLASH_SECONDS * 1000));
    } else if (!flashing) {
        timer.stop();
        phase = PAPER;
    }
    const auto found = source();
    image = found ? render_small(found->first, flashing ? phase : Layer(views->view), views->ghost,
                                 views->words ? found->second : no_text()) : QImage();
    canvas->update();
}

// ---------------------------------------------------------------- MERGE

MergeWindow::MergeWindow(App *a) : QWidget(a, ATTACHED), app(a)
{
    setWindowTitle("Merge pictures into a slideshow");
    setWindowModality(Qt::ApplicationModal);
    setAttribute(Qt::WA_DeleteOnClose);
    paint_it(this, BG);
    auto *all = line_up(this, QBoxLayout::TopToBottom, 12, 10);
    all->setSizeConstraint(QLayout::SetFixedSize);
    auto *upper = new QHBoxLayout;
    upper->setSpacing(12);
    all->addLayout(upper);
    table = list(this, app->face, {{"#", 36, false}, {"File", 230, true}, {"Border", 90, true}}, 12);
    table->viewport()->installEventFilter(this);
    table->installEventFilter(this);
    upper->addWidget(table);
    preview = new Preview(this, app, [this]() -> std::optional<std::pair<Attrs, Text>> {
        if (!table->currentItem())
            return {};
        const Picture &p = pictures[table->currentItem()->data(0, Qt::UserRole).toInt()];
        return std::pair(p.attrs, p.text);
    });
    upper->addWidget(preview, 0, Qt::AlignTop);
    all->addSpacing(8);
    summary = label(this, &app->face, "");
    all->addWidget(summary);
    all->addSpacing(8);
    auto *buttons = new Box(this);
    auto *line = line_up(buttons);
    auto add_button = [&](const QString &words, const QColor &back, std::function<void()> what) {
        line->addSpacing(3);
        line->addWidget(button(buttons, &app->face, words, 11, back, std::move(what)));
        line->addSpacing(3);
    };
    add_button("Add files...", BUTTON, [this] {
        add(ask::open_some(this, app->folder, "Attribute files (*.bin)")); });
    add_button("Remove", BUTTON, [this] { remove(); });
    line->addStretch();
    add_button("Create", BLUE, [this] { create(); });
    add_button("Close", BUTTON, [this] { close(); });
    all->addWidget(buttons);

    connect(table, &QTreeWidget::currentItemChanged, this, [this] { preview->show_picture(); });
    for (const char *name : {"reelfull", "chris"}) {
        const Bytes data = resource(QString(name) + ".bin");
        const Steg s = steg(data, 1);
        insert(name, {shown(data), s.border, s.text, name, VERSION});
    }
    table->setCurrentItem(table->topLevelItem(0));
    number();
    preview->show_picture();
    table->setFocus();
}

void MergeWindow::insert(const QString &label, const Picture &p)
{
    auto *item = add_row(table, {"", label, QString("%1 %2").arg(p.border).arg(NAMES[p.border])}, {1, 2});
    item->setData(0, Qt::UserRole, next);
    pictures[next++] = p;
}

Bytes MergeWindow::tape() const
{
    QList<Picture> all;
    for (int i = 0; i < table->topLevelItemCount(); ++i)
        all << pictures[table->topLevelItem(i)->data(0, Qt::UserRole).toInt()];
    return demo_tap(all, true);
}

// Number the rows and add up the tape.
void MergeWindow::number()
{
    const int count = table->topLevelItemCount();
    for (int i = 0; i < count; ++i)
        table->topLevelItem(i)->setText(0, QString::number(i + 1));
    if (!count) {
        summary->set_text("Add some .bin files to begin.");
        return;
    }
    const int seconds = even_round(tape_seconds(tape()));
    summary->set_text(QString::asprintf("Pictures: %d.  Tape length: %d:%02d.  Drag the rows to reorder them.",
                                        count, seconds / 60, seconds % 60));
}

void MergeWindow::add(const QStringList &paths)
{
    QStringList failed;
    bool some = false;
    for (const QString &path : paths) {
        const QFileInfo file(path);
        try {
            const Picture p = read_bin(path);
            ::hide(p);                           // can it go on a tape?
            app->folder = file.path();
            insert(file.fileName(), p);
            some = true;
        } catch (const FileError &e) {
            failed << file.fileName() + ": " + e.text();
        }
    }
    if (some)
        table->setCurrentItem(table->topLevelItem(table->topLevelItemCount() - 1));
    number();
    if (!failed.isEmpty())
        ask::error(this, failed.join('\n'));
}

void MergeWindow::remove()
{
    auto *item = table->currentItem();
    if (!item)
        return;
    auto *near = table->itemBelow(item) ? table->itemBelow(item) : table->itemAbove(item);
    pictures.remove(item->data(0, Qt::UserRole).toInt());
    delete item;
    if (near)
        table->setCurrentItem(near);
    number();
    preview->show_picture();
}

void MergeWindow::create()
{
    const int count = table->topLevelItemCount();
    if (!count)
        return;
    const QString typed = ask::save(this, app->folder, "slideshow", "Tapes (*.tap *.tzx)");
    if (typed.isEmpty())
        return;
    static const QRegularExpression ending("((\\.b[0-7])?\\.bin|\\.gif|(\\.(demo|fast|input|fchr|full))?\\.(tap|tzx))$",
                                           QRegularExpression::CaseInsensitiveOption);
    const QString base = QString(typed).remove(ending);
    const Bytes made = tape();
    if (app->write_set({{base + ".tap", made}, {base + ".tzx", demo_tzx(made, QFileInfo(base).fileName(), count)}}, this, typed))
        summary->set_text("Saved " + QFileInfo(base).fileName() + ".tap, " + QFileInfo(base).fileName() + ".tzx");
}

void MergeWindow::keyPressEvent(QKeyEvent *e)
{
    if (e->key() == Qt::Key_Escape)
        close();
}

// Del, and dragging the rows about
bool MergeWindow::eventFilter(QObject *o, QEvent *e)
{
    if (o == table) {
        if (e->type() != QEvent::KeyPress)
            return false;
        const int k = static_cast<QKeyEvent *>(e)->key();
        if (k == Qt::Key_Delete)
            remove();
        else if (k == Qt::Key_Escape)
            close();
        return k == Qt::Key_Delete || k == Qt::Key_Escape;
    }
    if (e->type() == QEvent::MouseButtonPress) {
        dragging = table->itemAt(static_cast<QMouseEvent *>(e)->position().toPoint());
    } else if (e->type() == QEvent::MouseButtonRelease) {
        dragging = nullptr;
    } else if (e->type() == QEvent::MouseMove && dragging) {
        auto *over = table->itemAt(static_cast<QMouseEvent *>(e)->position().toPoint());
        if (over && over != dragging) {
            const int to = table->indexOfTopLevelItem(over);
            const QSignalBlocker quiet(table);
            table->takeTopLevelItem(table->indexOfTopLevelItem(dragging));
            table->insertTopLevelItem(to, dragging);
            table->setCurrentItem(dragging);
            number();
        }
        return true;
    }
    return false;
}

// ---------------------------------------------------------------- SCREEN$: export

QMap<QString, QVariant> ExportWindow::defaults()
{
    return {{"bin", false}, {"gif", true}, {"tap", false}, {"tzx", true}, {"demo", true}, {"fast", true},
            {"loader", "auto"}, {"pad", true}, {"pilot", QString::number(PILOT, 'f', 1)}};
}

ExportWindow::ExportWindow(App *a) : QWidget(a, ATTACHED), app(a), overflows(a->screen->overflows())
{
    setWindowTitle("Export");
    setWindowModality(Qt::ApplicationModal);
    setAttribute(Qt::WA_DeleteOnClose);
    paint_it(this, BG);
    const QFont *font = &app->face;
    auto *all = line_up(this, QBoxLayout::LeftToRight, 14, 10);
    all->setSizeConstraint(QLayout::SetFixedSize);
    auto *side = new Box(this);
    auto *left = line_up(side, QBoxLayout::TopToBottom);
    all->addWidget(side, 0, Qt::AlignTop);
    all->addSpacing(14);
    preview = new Preview(this, app, [this]() -> std::optional<std::pair<Attrs, Text>> {
        const Picture &p = app->screen->picture;             // without any text that won't fit
        return std::pair(p.attrs, loses() ? trimmed(p.attrs, p.text) : p.text);
    });
    all->addWidget(preview, 0, Qt::AlignTop);

    auto *upper = new Box(side);
    auto *grid = new QGridLayout(upper);
    grid->setContentsMargins(0, 0, 0, 0);
    grid->setSpacing(0);
    left->addWidget(upper);
    left->addSpacing(8);
    out_dir = new Entry(upper, font, 52);
    base = new Entry(upper, font, 52);
    out_dir->setText(app->folder.isEmpty() ? QDir::toNativeSeparators(QDir::currentPath()) : app->folder);
    base->setText(app->screen->picture.name.isEmpty() ? "untitled" : app->screen->picture.name);
    for (Entry *e : {out_dir, base}) {
        e->above = 3;
        const int r = e == base;
        grid->addWidget(label(upper, font, r ? "Base name" : "Out dir"), r, 0, Qt::AlignLeft | Qt::AlignVCenter);
        grid->addWidget(e, r, 2, Qt::AlignVCenter);
        e->installEventFilter(this);
    }
    grid->setColumnMinimumWidth(1, 8);
    grid->setColumnMinimumWidth(3, 8);
    grid->setColumnStretch(2, 1);
    auto *look = new Box(upper, Box::Button);
    look->back = BUTTON;
    look->wide = app->icons.size + 14;
    look->high = app->icons.size + 8;
    look->set_image(app->icons["load"]);
    look->clicked = [this] {
        const QString folder = ask::folder(this, out_dir->text());
        if (!folder.isEmpty())
            out_dir->setText(folder);
    };
    grid->addWidget(look, 0, 4);
    for (int r : {0, 1})
        grid->setRowMinimumHeight(r, line_of(*font).height + 12);

    auto *groups = new Box(side);
    auto *across = line_up(groups);
    across->setSpacing(8);
    left->addWidget(groups);
    QWidget *boxes[3];
    for (int n = 0; n < 3; ++n) {
        static const char *const titles[] = {"Image", "Tape", "Wrapper"};
        across->addWidget(boxes[n] = new Group(groups, font, titles[n]), 0);
    }
    auto row = [&](QWidget *parent, int indent) {
        auto *r = new Box(parent);
        line_up(r)->addSpacing(indent);
        static_cast<QBoxLayout *>(parent->layout())->addWidget(r, 0, Qt::AlignLeft);
        return r;
    };
    tick(boxes[0], "bin", ".bin", "Raw data (768)");
    tick(boxes[0], "gif", ".gif", "Animated GIF");
    tick(boxes[1], "tap", ".tap", "");
    tick(boxes[1], "tzx", ".tzx", "");
    Box *r = row(boxes[1], 22);
    spin = new Spin(r, font);
    spin->box->setText(app->export_choices["pilot"].toString());
    r->layout()->addWidget(spin);
    r->layout()->setAlignment(spin, Qt::AlignVCenter);
    static_cast<QBoxLayout *>(r->layout())->addSpacing(4);
    r->layout()->addWidget(label(r, font, "pilot, seconds"));
    r = row(boxes[1], 44);
    r->layout()->addWidget(label(r, font, "Shorter Pilot Tones (faster LOAD)", GREY));
    tick(boxes[1], "pad", "NextPi0 pad (if <16K)", "", 22);
    tick(boxes[2], "fast", "Fast load", "Just the picture");
    r = row(boxes[2], 22);
    r->layout()->addWidget(label(r, font, "Fast loader:"));
    r->layout()->setAlignment(r->layout()->itemAt(r->layout()->count() - 1)->widget(), Qt::AlignVCenter);
    const QString active = app->screen->used() ? "steg" : "attr";
    for (const QString which : {"auto", "attr", "steg"}) {
        auto *b = loaders[which] = new Box(r, Box::Dot, font, which == "auto" ? "auto (" + active + ")" : which);
        b->clicked = [this, which] { pick_loader(which); };
        r->layout()->addWidget(b);
    }
    tick(boxes[2], "demo", "Demo wrap", "Reelmouth, keys, & LISTing");
    for (QWidget *b : boxes)
        static_cast<QBoxLayout *>(b->layout())->addStretch();

    left->addSpacing(10);
    left->addWidget(label(side, font, "Files - double-click a name to change it"));
    left->addSpacing(3);
    files = new Box(side);
    files->back = DARK;
    line_up(files, QBoxLayout::TopToBottom, 8, 6);
    left->addWidget(files);
    left->addSpacing(10);
    auto *buttons = new Box(side);
    auto *line = line_up(buttons);
    warning = speccy(LOST, 2, 2);
    warned = new Box(buttons, Box::Label);
    warned->border = 0;
    warned->set_image(&warning);
    make = button(buttons, font, "Create", 11, BLUE, [this] { create(); });
    line->addWidget(warned, 0, Qt::AlignVCenter);
    line->addStretch();
    line->addWidget(make);
    line->addSpacing(8);
    line->addWidget(button(buttons, font, "Cancel", 11, BUTTON, [this] { close(); }));
    left->addWidget(buttons);

    connect(base, &QLineEdit::textChanged, this, [this] { show_files(); });
    pick_loader(app->export_choices["loader"].toString());
    base->setFocus();
    base->selectAll();
}

Box *ExportWindow::tick(QWidget *parent, const QString &key, const QString &words, const QString &note, int indent)
{
    auto *line = static_cast<QBoxLayout *>(parent->layout());
    auto add = [&](Box *b, int by) {
        auto *r = new QHBoxLayout;
        r->addSpacing(by);
        r->addWidget(b);
        r->addStretch();
        line->addLayout(r);
    };
    auto *b = ticks[key] = new Box(parent, Box::Tick, &app->face, words);
    b->anchor = Qt::AlignLeft | Qt::AlignVCenter;
    b->on = app->export_choices[key].toBool();
    b->clicked = [this, b] { b->set_on(!b->on); show_files(); };
    add(b, indent);
    if (!note.isEmpty())
        add(label(parent, &app->face, note, GREY), 22 + indent);
    return b;
}

// The preview's text shows whether this loader would print it.
void ExportWindow::pick_loader(const QString &which)
{
    loader = which;
    for (auto i = loaders.begin(); i != loaders.end(); ++i)
        i.value()->set_on(i.key() == which);
    preview->views->set_words(which != "attr");
    show_files();
}

// The ending of every file that is ticked, in order.
QStringList ExportWindow::wanted() const
{
    QStringList ends;
    for (const QString kind : {"bin", "gif"})
        if (is(kind))
            ends << "." + kind;
    for (const QString code : {"fast", "demo"})
        for (const QString tape : {"tap", "tzx"})
            if (is(code) && is(tape))
                ends << "." + code + "." + tape;
    return ends;
}

bool ExportWindow::loses() const
{
    const QStringList ends = wanted();
    return overflows && std::any_of(ends.begin(), ends.end(), [](const QString &e) { return e != ".gif"; });
}

QString ExportWindow::name_of(const QString &end) const { return renamed.value(end, base->text().trimmed() + end); }

void ExportWindow::show_files()
{
    spin->setEnabled(is("tzx"));
    ticks["pad"]->setEnabled(is("tzx"));
    for (Box *b : loaders)
        b->setEnabled(is("fast"));
    editing.clear();
    while (QLayoutItem *item = files->layout()->takeAt(0)) {
        item->widget()->hide();
        item->widget()->deleteLater();
        delete item;
    }
    auto add = [this](const QString &words, const QColor &fore) {
        auto *b = label(files, &app->face, words, fore);
        b->back = DARK;
        files->layout()->addWidget(b);
        b->show();
        return b;
    };
    const QStringList ends = wanted();
    for (const QString &end : ends)
        add(name_of(end), FG)->doubled = [this, end](QMouseEvent *) { edit(end); };
    if (std::any_of(ends.begin(), ends.end(), [](const QString &e) { return e.startsWith(".demo"); }))
        add("INPUT.txt", FADED);
    if (ends.isEmpty())
        add("Nothing ticked", FADED);
    make->setEnabled(!ends.isEmpty());
    make->set_back(loses() ? RED : BLUE);
    warned->setVisible(loses());
    preview->show_picture();
}

// Change one name, with the part before the ending highlighted.
void ExportWindow::edit(const QString &end)
{
    finish();
    const QString name = name_of(end);
    const int row = int(wanted().indexOf(end));
    auto *line = static_cast<QBoxLayout *>(files->layout());
    line->itemAt(row)->widget()->hide();
    editor = new Entry(files, &app->face, 20, BUTTON);
    editor->setText(name);
    line->insertWidget(row, editor);
    editor->show();
    editor->setFocus();
    editor->setSelection(0, int(name.endsWith(end) ? name.size() - end.size() : name.lastIndexOf('.')));
    editing = end;
    editor->left = [this] { finish(); };
    editor->installEventFilter(this);
}

void ExportWindow::finish(bool keep)
{
    if (editing.isEmpty() || !editor)
        return;
    const QString end = std::exchange(editing, QString()), kind = end.mid(end.lastIndexOf('.'));
    QString name = editor->text().trimmed();
    editor->left = nullptr;
    if (keep && !name.isEmpty()) {
        if (!name.endsWith(kind, Qt::CaseInsensitive))
            name += kind;
        renamed.remove(end);
        if (name != name_of(end))
            renamed[end] = name;
    }
    show_files();
    base->setFocus();
}

double ExportWindow::pilot()
{
    bool ok;
    double seconds = spin->box->text().replace(',', '.').toDouble(&ok);
    seconds = std::min(std::max(ok ? seconds : PILOT, LEAST_PILOT), MOST_PILOT);
    spin->box->setText(QString::number(seconds, 'f', 1));
    return spin->box->text().toDouble();
}

// What goes in one file.
static Bytes build(const QString &end, QString title, const Picture &p, double pilot, bool pad, const QString &loader)
{
    if (end == ".bin")
        return ::hide(p);
    if (end == ".gif")
        return make_gif(p);
    const bool demo = end.startsWith(".demo");
    static const QRegularExpression kind("\\.(demo|fast)$");
    title.remove(kind);
    const Bytes tape = demo ? demo_tap({p}) : fast_tap(p, loader);
    if (end.endsWith(".tap"))
        return tape;
    return demo ? demo_tzx(tape, title, 1, pilot, pad) : make_tzx(tape, title, pilot, -1, {}, pad);
}

void ExportWindow::create()
{
    finish();
    const QStringList ends = wanted();
    const QString folder = out_dir->text().trimmed();
    static const QRegularExpression bad("[\\\\/:*?\"<>|]");
    QSet<QString> seen;
    for (const QString &end : ends) {
        const QString name = name_of(end);
        if (name.contains(bad) || name.startsWith('.'))
            return ask::error(this, "This name won't work: " + name);
        seen << name.toLower();
    }
    if (seen.size() < ends.size())
        return ask::error(this, "Two of the files have the same name.");
    if (!QFileInfo(folder).isDir())
        return ask::error(this, "There is no folder called " + folder);
    const double seconds = pilot();
    Picture all = app->screen->picture;
    if (all.name.isEmpty())
        all.name = clean_name(base->text());
    all.version = VERSION;
    Picture fits = all;
    fits.text = trimmed(all.attrs, all.text);
    QList<QPair<QString, Bytes>> made;
    const QString slash = folder.endsWith('/') || folder.endsWith('\\') ? "" : "/";
    try {
        for (const QString &end : ends) {
            const QString name = name_of(end);
            made << qMakePair(folder + slash + name, build(end, name.left(name.lastIndexOf('.')),
                                                           end == ".gif" ? all : fits, seconds, is("pad"), loader));
        }
    } catch (const NoRoom &e) {
        return ask::error(this, e.text() + "\n\nA .gif still works.");
    }
    if (!app->write_set(made, this))
        return;
    for (auto i = ticks.begin(); i != ticks.end(); ++i)
        app->export_choices[i.key()] = i.value()->on;
    app->export_choices["loader"] = loader;
    app->export_choices["pilot"] = spin->box->text();
    if (ends.contains(".bin")) {                 // so this counts as saving
        app->screen->picture.name = all.name;
        app->screen->picture.version = VERSION;
        app->screen->document->path = folder + slash + name_of(".bin");
        app->screen->document->saved = fits;
    }
    close();
    app->refresh();
}

void ExportWindow::keyPressEvent(QKeyEvent *e)
{
    if (e->key() == Qt::Key_Escape)
        close();
    else if ((e->key() == Qt::Key_Return || e->key() == Qt::Key_Enter) && !wanted().isEmpty())
        create();
}

bool ExportWindow::eventFilter(QObject *o, QEvent *e)
{
    if (e->type() != QEvent::KeyPress)
        return false;
    const int k = static_cast<QKeyEvent *>(e)->key();
    if (k != Qt::Key_Escape && k != Qt::Key_Return && k != Qt::Key_Enter)
        return false;
    if (o == editor)
        finish(k != Qt::Key_Escape);
    else
        keyPressEvent(static_cast<QKeyEvent *>(e));
    return true;
}

// ---------------------------------------------------------------- LIST

// Words to read and copy, but not to change. The caret moves, and is drawn here in our own colour.
class Reader : public QTextEdit {
public:
    Reader(QWidget *parent, const QFont &font, int chars, int lines, int padx, int pady) : QTextEdit(parent)
    {
        setFont(font);
        setFrameShape(QFrame::NoFrame);
        setReadOnly(true);
        setTextInteractionFlags(Qt::TextSelectableByMouse | Qt::TextSelectableByKeyboard);
        setContextMenuPolicy(Qt::NoContextMenu);
        setCursorWidth(0);
        document()->setDocumentMargin(0);
        setViewportMargins(padx + 1, pady + 1, padx + 1, pady + 1);
        setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
        QPalette p = palette();
        p.setColor(QPalette::Base, DARK);
        p.setColor(QPalette::Window, DARK);
        p.setColor(QPalette::Text, FG);
        chosen_colours(p);
        setPalette(p);
        setAutoFillBackground(true);
        hint = {chars * width_of(font, "0") + 2 * padx + 2, lines * line_of(font).height + 2 * pady + 2};
        blink.start(600);
        connect(&blink, &QTimer::timeout, this, [this] { lit = !lit; viewport()->update(); });
        connect(this, &QTextEdit::cursorPositionChanged, this, [this] { lit = true; blink.start(600); viewport()->update(); });
    }
    QSize sizeHint() const override { return hint; }
    QSize hint;
    bool caret = true;
    std::function<void()> chosen;                // the caret or what is selected may have moved
    // Scroll until this part of it can be seen: just enough if it is near, or to the middle
    void see(int position)
    {
        QTextCursor c(document());
        c.setPosition(position);
        const QRect r = cursorRect(c);
        const int high = viewport()->height(), now = verticalScrollBar()->value();
        if (r.top() >= 0 && r.bottom() < high)
            return;
        const int by = r.top() < 0 ? r.top() : r.bottom() + 1 - high;
        verticalScrollBar()->setValue(now + (std::abs(by) <= high / 3 ? by : r.center().y() - high / 2));
    }
protected:
    void tell() { if (chosen) chosen(); }
    void mousePressEvent(QMouseEvent *e) override
    {
        QTextEdit::mousePressEvent(e);
        if (e->button() == Qt::LeftButton)
            tell();
    }
    void mouseDoubleClickEvent(QMouseEvent *e) override
    {
        QTextEdit::mouseDoubleClickEvent(e);
        if (e->button() == Qt::LeftButton)
            tell();
    }
    void mouseMoveEvent(QMouseEvent *e) override
    {
        QTextEdit::mouseMoveEvent(e);
        if (e->buttons() & Qt::LeftButton)
            tell();
    }
    void mouseReleaseEvent(QMouseEvent *e) override
    {
        QTextEdit::mouseReleaseEvent(e);
        if (e->button() == Qt::LeftButton)
            tell();
    }
    void keyReleaseEvent(QKeyEvent *e) override
    {
        QTextEdit::keyReleaseEvent(e);
        static const QList<int> moves{Qt::Key_Left, Qt::Key_Right, Qt::Key_Up, Qt::Key_Down, Qt::Key_Home,
                                      Qt::Key_End, Qt::Key_PageUp, Qt::Key_PageDown, Qt::Key_A};
        if (moves.contains(e->key()))            // letting go of Alt, say, has not chosen anything
            tell();
    }
    void paintEvent(QPaintEvent *e) override
    {
        QTextEdit::paintEvent(e);
        if (caret && lit && hasFocus()) {
            const QRect r = cursorRect();
            QPainter(viewport()).fillRect(std::max(0, r.x() - 1), r.y(), 2, r.height(), ACCENT);
        }
    }
private:
    QTimer blink;
    bool lit = true;
};

static void write_in(QTextEdit *box, const QString &words, const QColor &colour)
{
    QTextCursor c(box->document());
    c.movePosition(QTextCursor::End);
    QTextBlockFormat line;
    // only if it has to, because this moves the letters down too
    if (const int high = line_of(box->font()).height; QFontMetrics(box->font()).lineSpacing() != high)
        line.setLineHeight(high, QTextBlockFormat::FixedHeight);
    c.mergeBlockFormat(line);
    QTextCharFormat f;
    f.setForeground(colour);
    c.insertText(words, f);
}

HelpWindow::HelpWindow(App *app) : QWidget(nullptr, Qt::Window)
{
    setWindowTitle("Keys");
    setAttribute(Qt::WA_DeleteOnClose);
    paint_it(this, BG);
    QFont font = app->fixed_face;
    font.setPixelSize(std::max(12, std::min(16, app->face.pixelSize() + 1)));
    auto *reader = new Reader(this, font, 80, 36, 10, 8);
    box = reader;
    reader->caret = false;
    reader->hint += QSize(17, 0);
    box->setLineWrapMode(QTextEdit::NoWrap);
    box->setVerticalScrollBarPolicy(Qt::ScrollBarAlwaysOn);
    line_up(this, QBoxLayout::LeftToRight, 12, 10)->addWidget(box);
    const QString keys = QString::fromUtf8(resource("KEYS.txt")).remove('\r');
    const qsizetype from = keys.indexOf("THE BUTTONS"), to = keys.indexOf("\nTHE DEMO AND SLIDESHOW TAPES");
    for (const QString &line : keys.mid(from, to - from).split('\n')) {
        const bool heading = !line.isEmpty() && !line.startsWith(' ');
        const bool title = heading && line.left(5) == line.left(5).toUpper();
        write_in(box, line + "\n", title ? ACCENT : heading ? QColor(0x7f, 0xb0, 0xff) : FG);
    }
    box->moveCursor(QTextCursor::Start);
    box->setFocus();
}

void HelpWindow::keyPressEvent(QKeyEvent *e)
{
    if (e->key() == Qt::Key_Escape || e->key() == Qt::Key_F1)
        close();
}

// ---------------------------------------------------------------- PEEK

PeekWindow::PeekWindow(App *a)
    : QWidget(nullptr, Qt::Window | Qt::CustomizeWindowHint | Qt::WindowTitleHint | Qt::WindowSystemMenuHint
                           | Qt::WindowMinimizeButtonHint | Qt::WindowCloseButtonHint | Qt::MSWindowsFixedSizeDialogHint), app(a)
{
    setWindowTitle("PEEK");
    setAttribute(Qt::WA_DeleteOnClose);
    paint_it(this, BG);
    fixed = app->fixed_face;
    fixed.setPixelSize(std::max(13, app->face.pixelSize() + 2));
    fixed.setBold(true);
    auto *all = line_up(this, QBoxLayout::TopToBottom, 12, 10);
    all->setSizeConstraint(QLayout::SetFixedSize);
    // the longest string fits with a little to spare: rows of RANDOMIZEs, with a name and version
    auto add = [&](const QString &title, int lines) {
        all->addSpacing(4);
        all->addWidget(label(this, &app->face, title, GREY), 0, Qt::AlignLeft);
        all->addSpacing(2);
        auto *box = new Reader(this, fixed, 80, lines, 8, 6);
        box->setWordWrapMode(QTextOption::WordWrap);
        box->setVerticalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
        box->setFixedSize(box->hint);
        all->addWidget(box);
        box->chosen = [this, box] { mark(box); };
        return box;
    };
    words = add("The steg: what, and how many bits", 14);
    hexes = add("The same in hex and binary", 6);
    warning = speccy(LOST, 2, 2);
    lost = new Box(this, Box::Label);
    lost->border = 0;
    lost->high = 16;
    lost->wide = warning.width();
    lost->set_image(&warning);
    all->addSpacing(8);
    all->addWidget(lost, 0, Qt::AlignLeft);
    follow();
    words->setFocus();
}

// Fill the boxes, if the picture has changed since last time.
void PeekWindow::show_picture()
{
    static const QColor kinds[] = {colour(10), colour(3), colour(13), colour(11), colour(12), colour(14)};
    const Picture &p = app->screen->picture;
    if (shown && shown->same(p))
        return;
    shown = p;
    places.clear();
    groups.clear();
    for (QTextEdit *box : {words, hexes}) {
        box->clear();
        box->setExtraSelections({});
    }
    int at = 0, across = 0;
    for (const Part &part : ::peek(p.attrs, p.border, trimmed(p.attrs, p.text), p.name, VERSION)) {
        const QColor c = part.kind < 0 ? FG : kinds[part.kind];
        write_in(words, part.words, c);
        if (!part.same.isEmpty()) {
            if (across)
                write_in(hexes, " ", FG);
            write_in(hexes, part.same, c);
            across += across > 0;
            places << Place{at, at + int(part.words.size()), across, across + int(part.same.size())};
            across += int(part.same.size());
        }
        at += int(part.words.size());
    }
    for (QTextEdit *box : {words, hexes})
        box->moveCursor(QTextCursor::Start);
    if (places.size() > 3)                       // the flag, the border and the length come before the text
        for (Printing g : printing(pack(trimmed(p.attrs, p.text))))
            groups << Printing{g.first + 3, g.last + 3, g.squares};
    lost->set_image(&warning);
    lost->setVisible(app->screen->overflows());
}

// Find what is chosen in one box, and mark it in both. With the Text and Select tools, mark the
// squares that it prints on too, and the rest of what it takes to print there.
void PeekWindow::mark(QTextEdit *box)
{
    const QTextCursor c = box->textCursor();
    const int first = c.selectionStart(), last = c.selectionEnd();
    QSet<int> found;
    for (int n = 0; n < places.size(); ++n) {
        // the space after a part in hex counts as the part
        const Place &p = places[n];
        const int start = box == hexes ? p.low : p.start, end = box == hexes ? p.high + 1 : p.end;
        if ((start <= first && first < end) || (first < end && start < last))
            found << n;
    }
    if (app->typing() || app->selecting()) {
        Cells squares;
        const QSet<int> chosen = found;
        for (const Printing &g : groups) {
            bool some = false;
            for (int n = g.first; n < g.last; ++n)
                some |= chosen.contains(n);
            for (int n = g.first; some && n < g.last; ++n)
                found << n;
            if (some)
                squares += g.squares;
        }
        picking = true;
        app->show_printed(squares);
        picking = false;
    }
    light(found);
}

// Keep up with the picture, and with the caret or the selection: mark what prints there.
void PeekWindow::follow()
{
    show_picture();
    const Cells squares = app->pointed();
    const auto &chosen = app->printed;
    auto same = [](const std::optional<App::Printed> &a, const std::optional<App::Printed> &b) {
        return !a || !b ? !a == !b : a->caret == b->caret && a->picture.same(b->picture) && a->squares == b->squares;
    };
    const bool again = followed && followed->shown.same(*shown) && followed->squares == squares
        && same(followed->printed, chosen) && selection == app->chosen_by();
    const bool some = followed && !followed->squares.isEmpty();
    followed = Followed{*shown, squares, chosen};
    selection = app->chosen_by();
    if (again || picking || (squares.isEmpty() && !some))
        return;
    for (QTextEdit *box : {words, hexes})
        if (QTextCursor c = box->textCursor(); c.hasSelection()) {
            const int from = box->verticalScrollBar()->value();
            c.setPosition(c.position());
            box->setTextCursor(c);
            box->verticalScrollBar()->setValue(from);
        }
    QSet<int> found;
    for (const Printing &g : groups)
        if (g.squares.intersects(squares))
            for (int n = g.first; n < g.last; ++n)
                found << n;
    light(found);
}

// Mark these places in both boxes, and bring the first into view.
void PeekWindow::light(const QSet<int> &found)
{
    QList<QTextEdit::ExtraSelection> in_words, in_hexes;
    auto add = [](QList<QTextEdit::ExtraSelection> &to, QTextEdit *where, int a, int b) {
        QTextEdit::ExtraSelection s;
        s.cursor = QTextCursor(where->document());
        s.cursor.setPosition(a);
        s.cursor.setPosition(b, QTextCursor::KeepAnchor);
        s.format.setBackground(ACCENT);
        s.format.setForeground(Qt::black);
        to << s;
    };
    int first = -1;
    for (int n = 0; n < places.size(); ++n)
        if (found.contains(n)) {
            add(in_words, words, places[n].start, places[n].end);
            add(in_hexes, hexes, places[n].low, places[n].high);
            first = first < 0 ? n : first;
        }
    words->setExtraSelections(in_words);
    hexes->setExtraSelections(in_hexes);
    if (first >= 0) {
        static_cast<Reader *>(words)->see(places[first].start);
        static_cast<Reader *>(hexes)->see(places[first].low);
    }
}

void PeekWindow::keyPressEvent(QKeyEvent *e)
{
    if (e->key() == Qt::Key_Escape)
        close();
}

// ---------------------------------------------------------------- CAT: the tape browser

constexpr int SCREEN_PIXELS = 6144;              // bytes of pixels before a SCREEN$'s attributes

TapeBrowser::TapeBrowser(App *a, const QString &title, const QList<Block> &b, const QString &message)
    : QWidget(a, ATTACHED), app(a), blocks(b), flagged(flagged_by(b))
{
    setWindowTitle(title);
    setWindowModality(Qt::ApplicationModal);
    paint_it(this, BG);
    const QFont *font = &app->face;
    auto *all = line_up(this, QBoxLayout::TopToBottom, 12, 10);
    all->setSizeConstraint(QLayout::SetFixedSize);
    all->addWidget(label(this, font, message));
    all->addSpacing(8);
    QList<QStringList> rows;
    QFont small = *font;
    small.setPixelSize(13);
    int widest = 0;
    for (int i = 0; i < blocks.size(); ++i) {
        rows << describe_block(blocks[i], flagged[i]);
        widest = std::max(widest, width_of(small, rows[i][1]) + 16);
    }
    auto *middle = new QHBoxLayout;
    middle->setSpacing(12);
    all->addLayout(middle);
    table = list(this, *font, {{"#", 36, false}, {"Type", 90, true}, {"Name", std::min(std::max(widest, 110), 340), true},
                               {"Length", 64, false}, {"Start", 60, false}, {"OK", 72, false}}, 17);
    for (int i = 0; i < rows.size(); ++i)
        add_row(table, QStringList{QString::number(i + 1)} + rows[i], {1, 2});
    table->installEventFilter(this);
    middle->addWidget(table);

    auto *right = new Box(this);
    auto *down = line_up(right, QBoxLayout::TopToBottom);
    middle->addWidget(right);
    frame = new Box(right);                      // shows the hidden border
    line_up(frame, QBoxLayout::TopToBottom, 12, 12);
    canvas = new Picture_view(frame, &image, {512, 384}, true);
    frame->layout()->addWidget(canvas);
    down->addWidget(frame);
    down->addSpacing(6);
    auto *under = new Box(right);
    auto *line = line_up(under);
    down->addWidget(under);
    auto *buttons = new Box(under);
    hint = label(under, font, "", YELLOW);
    full = new Box(under, Box::Tick, font, "Render full SCREEN$");
    line->addWidget(buttons);
    line->addSpacing(6);
    line->addWidget(hint, 0, Qt::AlignVCenter);
    line->addStretch();
    line->addWidget(full, 0, Qt::AlignVCenter);
    views = std::make_unique<Views>(buttons, app, false, hint, [this] { show_picture(); });
    full->clicked = [this] {                     // keep the same attributes in view
        full->set_on(!full->on);
        go(slider->value + (full->on ? -SCREEN_PIXELS : SCREEN_PIXELS));
    };

    all->addSpacing(10);
    auto *slide = new Box(this);
    line = line_up(slide);
    all->addWidget(slide);
    all->addSpacing(10);
    slider = new Slider(slide);
    slider->moved = [this](int to) { go(to); };
    hex = new Entry(slide, font, 6, Qt::white, Qt::black);
    hex->sunk = true;
    hex->setAlignment(Qt::AlignCenter);
    hex->left = [this] { typed(); };
    hex->installEventFilter(this);
    line->addWidget(slider, 1, Qt::AlignVCenter);
    line->addSpacing(8);
    line->addWidget(hex, 0, Qt::AlignVCenter);
    line->addSpacing(8);
    for (int step : {1, -1}) {
        auto *b = button(slide, font, QString(QChar(step > 0 ? 0x25b2 : 0x25bc)), 3, BUTTON,
                         [this, step] { go(slider->value + step); });
        b->pady = 1;
        b->fore = FG;
        b->repeat = 30;
        line->addSpacing(1);
        line->addWidget(b);
        line->addSpacing(1);
    }

    auto *last = new Box(this);
    line = line_up(last);
    all->addWidget(last);
    line->addStretch();
    line->addWidget(button(last, font, "Load", 10, BLUE, [this] { load(); }));
    line->addSpacing(8);
    line->addWidget(button(last, font, "Cancel", 10, BUTTON, [this] { close(); }));

    connect(&timer, &QTimer::timeout, this, [this] { phase = other(phase); show_picture(); });
    // the longest block is the likeliest place to look
    int longest = 0;
    for (int i = 0; i < blocks.size(); ++i)
        if (blocks[i].data.size() > blocks[longest].data.size())
            longest = i;
    table->setCurrentItem(table->topLevelItem(longest));
    table->scrollToItem(table->currentItem());
    connect(table, &QTreeWidget::currentItemChanged, this, [this] { go(0); });
    table->setFocus();
    go(0);
}

void TapeBrowser::run()
{
    QEventLoop waiting;
    loop = &waiting;
    show();
    waiting.exec();
    loop = nullptr;
}

void TapeBrowser::closeEvent(QCloseEvent *)
{
    timer.stop();
    if (loop)
        loop->quit();
}

const Block &TapeBrowser::block() const { return blocks[std::max(0, chosen_row(table))]; }

// Move the pointer, keeping the whole picture inside the block if it fits.
void TapeBrowser::go(int position)
{
    const int size = full->on ? SCREEN_PIXELS + SIZE : SIZE, last = std::max(0, int(block().data.size()) - size);
    slider->set(std::min(std::max(position, 0), last), last);
    show_picture();
}

void TapeBrowser::typed()
{
    QString t = hex->text().trimmed();
    while (t.startsWith('$') || t.startsWith('#'))
        t.remove(0, 1);
    bool ok;
    const int to = t.toInt(&ok, 16);
    go(ok ? to : slider->value);                 // not hex: put the old position back
}

// The bytes in view, with black for any that the block doesn't have.
Bytes TapeBrowser::window() const
{
    const int size = full->on ? SCREEN_PIXELS + SIZE : SIZE;
    return block().data.mid(slider->value, size).leftJustified(size, '\0');
}

// What is hidden in the attributes in view, or nothing if there isn't any or T is off.
std::optional<Steg> TapeBrowser::hidden() const
{
    if (full->on || !views->words)
        return {};
    const Steg found = steg(window(), flagged[std::max(0, chosen_row(table))]);
    return found.summary == "no steg" ? std::nullopt : std::optional(found);
}

// A 6912-byte SCREEN$
static QImage render_screen(const Bytes &data, bool swapped)
{
    QImage image(256, 192, QImage::Format_RGB32);
    for (int y = 0; y < 192; ++y)
        for (int x = 0; x < 256; ++x) {
            const int line = (y & 0xC0) << 5 | (y & 7) << 8 | (y & 0x38) << 2;
            const int a = u8(data, SCREEN_PIXELS + y / 8 * COLS + x / 8);
            bool lit = u8(data, line + x / 8) >> (7 - x % 8) & 1;
            if (swapped && a & FLASH)
                lit = !lit;
            image.setPixel(x, y, rgb(layer_colour(a, lit ? INK : PAPER)));
        }
    return image;
}

void TapeBrowser::show_picture()
{
    const Bytes data = window();
    const auto found = hidden();
    hex->setText(QString::asprintf("%04X", slider->value));
    for (Box *b : views->all)
        b->setEnabled(!full->on);
    const Bytes attrs = data.last(SIZE);
    const bool flashing = full->on ? std::any_of(attrs.begin(), attrs.end(), [](char a) { return a & FLASH; })
                                   : views->view == SHOW_FLASH;
    if (flashing && !timer.isActive()) {
        timer.start(even_round(FLASH_SECONDS * 1000));
    } else if (!flashing) {
        timer.stop();
        phase = PAPER;
    }
    if (full->on) {
        image = enlarged(render_screen(data, phase == INK), 2);
    } else {
        Attrs raw;
        for (char a : data)
            raw << quint8(a);
        image = enlarged(render_small(raw, flashing ? phase : Layer(views->view), false,
                                      found ? found->text : no_text()), 2);
    }
    frame->set_back(found ? colour(found->border) : BG);
    static_cast<Picture_view *>(canvas)->lined = !full->on;
    canvas->update();
}

void TapeBrowser::load()
{
    Picture p;
    p.attrs = ::shown(window().last(SIZE));
    if (const auto found = hidden()) {
        p.border = found->border;
        p.text = found->text;
        p.name = found->name;
        p.version = found->version;
    }
    result = {p, QString::asprintf("block %d at %04X", chosen_row(table) + 1, slider->value)};
    close();
}

void TapeBrowser::keyPressEvent(QKeyEvent *e)
{
    static const QMap<int, int> steps{{Qt::Key_Left, -1}, {Qt::Key_Right, 1}, {Qt::Key_PageUp, -COLS}, {Qt::Key_PageDown, COLS}};
    if (e->key() == Qt::Key_Escape)
        close();
    else if (steps.contains(e->key()))
        go(slider->value + steps[e->key()]);
}

bool TapeBrowser::eventFilter(QObject *o, QEvent *e)
{
    if (e->type() != QEvent::KeyPress)
        return false;
    auto *press = static_cast<QKeyEvent *>(e);
    const int k = press->key();
    if (o == hex) {                              // let the cursor move in there
        if (k == Qt::Key_Return || k == Qt::Key_Enter)
            typed();
        else if (k == Qt::Key_Escape)
            close();
        return k == Qt::Key_Return || k == Qt::Key_Enter || k == Qt::Key_Escape;
    }
    if (k == Qt::Key_Left || k == Qt::Key_Right || k == Qt::Key_PageUp || k == Qt::Key_PageDown || k == Qt::Key_Escape) {
        keyPressEvent(press);                    // the table has uses of its own for these
        return true;
    }
    return false;
}
