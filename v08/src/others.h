// The windows that the buttons along the top open, and the Text window.
#pragma once
#include "app.h"

class QTextEdit;
class QTreeWidget;
class QScrollBar;

// Every character and keyword that can go in a picture's text.
class Palette : public QWidget {
public:
    explicit Palette(App *);
protected:
    void keyPressEvent(QKeyEvent *) override;
    bool eventFilter(QObject *, QEvent *) override;
    void paintEvent(QPaintEvent *) override;
private:
    App *app;
    QWidget *canvas;
    Box *hint;
    QImage sheet;
    int over = -1;
};

// I, P and F, G if it is wanted, and T, as icons that explain themselves in hint.
struct Views {
    Views(Box *parent, App *, bool with_ghost, Box *hint, std::function<void()> changed);
    void set_view(int);
    void set_words(bool);
    int view = SHOW_PAPER;
    bool ghost = false, words = true;
    QList<Box *> all;
};

// A small picture with view buttons under it. source returns its squares and text, or nothing.
class Preview : public Box {
public:
    using Source = std::function<std::optional<std::pair<Attrs, Text>>()>;
    Preview(QWidget *parent, App *, Source);
    void show_picture();
    std::unique_ptr<Views> views;
    QImage image;
private:
    Source source;
    QWidget *canvas;
    Box *hint;
    Layer phase = PAPER;
    QTimer timer;
    bool eventFilter(QObject *, QEvent *) override;
};

// Collect .bin files, put them in order, and write them all to one tape.
class MergeWindow : public QWidget {
public:
    explicit MergeWindow(App *);
    void add(const QStringList &paths);
    void create();
    void remove();
    QTreeWidget *table;
protected:
    void keyPressEvent(QKeyEvent *) override;
    bool eventFilter(QObject *, QEvent *) override;
private:
    void insert(const QString &label, const Picture &);
    void number();
    Bytes tape() const;
    App *app;
    Preview *preview;
    Box *summary;
    QMap<int, Picture> pictures;                 // by the number that each row carries
    int next = 0;
    class QTreeWidgetItem *dragging = nullptr;
};

// Choose what to make from the picture. The list shows each file's name, and a double-click
// changes it.
class ExportWindow : public QWidget {
public:
    explicit ExportWindow(App *);
    static QMap<QString, QVariant> defaults();
    QMap<QString, Box *> ticks;
    QMap<QString, Box *> loaders;
    Entry *out_dir, *base;
    Spin *spin;
    Preview *preview;
    Box *files, *make, *warned;
    QStringList wanted() const;
    QString name_of(const QString &end) const;
    void show_files();
    void pick_loader(const QString &);
    void edit(const QString &end);
    void finish(bool keep = true);
    void create();
    QPointer<Entry> editor;
protected:
    void keyPressEvent(QKeyEvent *) override;
    bool eventFilter(QObject *, QEvent *) override;
private:
    Box *tick(QWidget *parent, const QString &key, const QString &label, const QString &note, int indent = 0);
    bool is(const QString &key) const { return ticks[key]->on; }
    bool loses() const;
    double pilot();
    App *app;
    bool overflows;
    QString loader, editing;
    QMap<QString, QString> renamed;
    QImage warning;
};

// Every key. The first part of KEYS.txt
class HelpWindow : public QWidget {
public:
    explicit HelpWindow(App *);
protected:
    void keyPressEvent(QKeyEvent *) override;
private:
    QTextEdit *box;
};

// What would go in the steg if the picture were saved now, and the same again in hex and binary.
// Choosing part of it in either box marks it in both.
class PeekWindow : public QWidget {
public:
    explicit PeekWindow(App *);
    void show_picture();
    void mark(QTextEdit *);
    QTextEdit *words, *hexes;
protected:
    void keyPressEvent(QKeyEvent *) override;
private:
    struct Place { int start, end, low, high; };
    App *app;
    std::optional<Picture> shown;
    QList<Place> places;
    Box *lost;
    QImage warning;
    QFont fixed;
    bool busy = false;
};

// Pick a block and slide along it, looking for a picture. After run(), result holds the picture and
// a description of where it was, if one was chosen.
class TapeBrowser : public QWidget {
public:
    TapeBrowser(App *, const QString &title, const QList<Block> &, const QString &message);
    void run();
    std::optional<std::pair<Picture, QString>> result;
    void go(int position);
    void load();
    QTreeWidget *table;
    Entry *hex;
    Slider *slider;
    Box *full;
    std::unique_ptr<Views> views;
protected:
    void keyPressEvent(QKeyEvent *) override;
    void closeEvent(QCloseEvent *) override;
    bool eventFilter(QObject *, QEvent *) override;
private:
    friend struct Tester;
    const Block &block() const;
    Bytes window() const;
    std::optional<Steg> hidden() const;
    void show_picture();
    void typed();
    App *app;
    QList<Block> blocks;
    QList<int> flagged;
    QWidget *canvas;
    Box *frame, *hint;
    QImage image;
    Layer phase = PAPER;
    QTimer timer;
    class QEventLoop *loop = nullptr;
};
