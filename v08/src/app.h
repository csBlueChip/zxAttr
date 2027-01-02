// The main window: the picture, three clipboards, and the tools.
#pragma once
#include "ask.h"
#include "tk.h"
#include <QGridLayout>
#include <QMainWindow>
#include <QPointer>
#include <array>
#include <memory>

class App;
class Palette;
class QMenuBar;

enum View { SHOW_PAPER = PAPER, SHOW_INK = INK, SHOW_FLASH };

// Where a picture came from: its .bin, if there is one, and how it was when it was last the same as
// that. It goes with the picture when a clipboard is swapped.
struct Document {
    Picture saved;
    QString path;
};
struct Loaded {
    Picture picture;
    std::shared_ptr<Document> document;
};
using State = std::array<Loaded, 4>;             // the main picture and the clipboards

// Copied cells, of any shape. words is whether the text came too.
struct Clip {
    Clip() = default;
    Clip(const class Screen &, const Cells &, const QList<Layer> &, bool words);
    QList<Layer> layers;
    int border = 0, w = 0, h = 0;
    QMap<std::pair<int, int>, quint8> cells;     // by row, then column
    QMap<std::pair<int, int>, std::string> text;
    bool words = false;
};

// A clip that is being placed. It came from the clipboard, or was lifted from cells by the arrow
// keys. Its colours and its text can be in different places.
struct Piece {
    Clip clip;
    Screen *screen;
    std::optional<Cells> lifted;
    QPoint home, at, words_at;
    bool text_last = false;                      // did the text move last?
    bool see_through = false;
    std::optional<std::pair<Screen *, QPoint>> mouse;        // the last square that the mouse was over
    Cells outline() const;
};

struct Mouse {
    QPoint at;
    int button;                                  // 1 or 3
    bool shift, ctrl;
};

// A 32x24 picture: the main one, or a clipboard.
class Screen : public QWidget {
public:
    Screen(QWidget *parent, App *, bool grid);
    Picture picture;
    std::shared_ptr<Document> document;
    int view = SHOW_PAPER;
    bool words = true;                           // show the text, and work on it
    bool squared = false;                        // a clipboard's grid
    // the main picture has a separate setting for RUN FLASH, so that starts out clean
    bool ghost, flash_ghost = false;
    bool &ghosts() { return grid && view == SHOW_FLASH ? flash_ghost : ghost; }
    int cell = 0, left = 0, top = 0;
    const bool grid;

    void put(const Loaded &);
    Loaded copy() const;                         // saving one won't make the other count as saved
    bool unsaved() const { return !picture.same(document->saved); }
    int used() const { return int(pack(picture.text).size()); }
    bool overflows() const { return used() > room(picture.attrs); }
    QList<Layer> layers() const;                 // the ones that editing here works on
    QPoint cell_at(QPoint) const;
    void place(const QRect &, int cell);
    void draw(const Attrs &, const Text &, Layer phase);
    void outline(const Cells &);
    void show_cross(std::optional<QPoint>);
    void rubber(const QRect *);
    std::optional<QPoint> cross_at;

protected:
    void paintEvent(QPaintEvent *) override;
    void mousePressEvent(QMouseEvent *) override;
    void mouseReleaseEvent(QMouseEvent *) override;
    void mouseMoveEvent(QMouseEvent *) override;
    void mouseDoubleClickEvent(QMouseEvent *) override;
    void leaveEvent(QEvent *) override;

private:
    struct Look {
        int main = -1, dot = -1;
        bool lined = false;
        std::string letter;
        int fore = 0;                            // of the letter: a colour, or 16 or 17 for the greys
        bool operator==(const Look &) const = default;
    };
    void draw_square(int i);
    App *app;
    std::vector<Look> looks;
    std::optional<QRgb> closing;                 // of the line that closes the grid
    QImage image;
    Cells outlined;
    std::optional<QRect> band;
};

class App : public QMainWindow {
public:
    App();
    Screen *screen;                              // the main one
    std::array<Screen *, 3> clips;
    QFont face, clip_face, palette_face, fixed_face;
    IconSet icons, small_icons;
    LabelSet labels, top_labels;
    QString folder;
    QMap<QString, QVariant> export_choices;
    QWidget *area;

    void refresh();
    void commit(const std::shared_ptr<State> &before);
    std::shared_ptr<State> state() const;
    void set_status(const QString &);
    void explain(QWidget *, const QString &);
    bool write_set(const QList<QPair<QString, Bytes>> &files, QWidget *parent, const QString &asked = "");
    void type_codes(const std::string &codes, bool over = false);
    void type_keyword(const QString &word, bool over = false);
    void key(QKeyEvent *);
    void key_up(QKeyEvent *);

    // the mouse, on any screen
    void press(Screen *, const Mouse &, bool diagonal = false, bool twice = false);
    void move_on(Screen *, const Mouse &);
    void release(const Mouse &);
    void hover(Screen *, const Mouse &);

    // what the buttons, menus and keys do
    void new_picture();
    void open(bool browse = false);
    bool save(bool ask = false);
    void export_files();
    void merge();
    void help();
    void peek();
    void clear();
    void undo();
    void redo();
    void cut(bool everything = false);
    bool copy(bool everything = false);
    void paste();
    void remove(bool everything = false);
    void select_all();
    void swap();
    void promote(Layer from);
    void duplicate();
    void toggle_flash();
    void toggle_fullscreen();
    void set_tool(const QString &);
    void load_picture(const Loaded &);

    bool flashing() const { return screen->view == SHOW_FLASH; }

    // what PEEK and the picture tell each other
    struct Printed { std::optional<QPoint> caret; Picture picture; Cells squares; };
    std::optional<Printed> printed;              // what PEEK has chosen, in Text mode
    bool typing() const { return tool == "Text" && !flashing(); }
    bool selecting() const { return tool == "Select" && !floating; }
    Cells pointed() const;
    void show_printed(const Cells &);
    int chosen_by() const { return selection ? selection->made : 0; }

    void layout_all();

protected:
    void closeEvent(QCloseEvent *) override;
    void changeEvent(QEvent *) override;
    bool eventFilter(QObject *, QEvent *) override;
    void keyPressEvent(QKeyEvent *e) override { key(e); }
    void keyReleaseEvent(QKeyEvent *e) override { key_up(e); }
    bool focusNextPrevChild(bool) override { return false; }

private:
    friend class Screen;
    friend struct Tester;
    struct Selection {
        Screen *screen;
        Cells cells;
        int made = ++count;                      // no two are the same, even with the same squares
        static inline int count = 0;
    };
    struct Drag { QPoint start, last; std::shared_ptr<State> before; int button; bool flip; };
    struct Band { Screen *screen; QPoint from; Cells already; bool remove; };
    struct Line { Box *row, *name, *count; };
    enum Said { MESSAGE, TIP, PLACE };

    void build_menu();
    void build_top();
    void build_panel();
    void build_strip();
    void build_clip(int);
    Box *clip_button(int n, const char *icon, const QString &tip, std::function<void()> what);
    void say(const QString &, Said);
    void show_place(QPoint, int attr);
    void fit_window();
    void set_text_size(int);
    QSize panel_size();
    void arrange(const QRect &);
    void place_top(int room);
    void place_strips();
    struct Sizes { int small, button, pad, column; };
    static Sizes clip_sizes(int cell);
    bool picture_only() const { return isFullScreen() && flashing(); }

    void draw_outlines();
    void show_steg();
    void flash_used(int times = 4);
    void run_flash();
    void flash();
    void restore(const State &);
    void step(QList<std::shared_ptr<State>> &from, QList<std::shared_ptr<State>> &to);
    void start_name();
    void finish_name();
    void replace(Screen *, const Loaded &);
    void take(int n);
    void give(int n);
    void empty(int n);
    void trade(Screen *);
    bool type_key(QKeyEvent *);
    void tool_changed();
    void settle();
    void cancel();
    const Selection *chosen();
    std::pair<QList<Layer>, bool> working_on(const Screen *, bool everything = false) const;
    void erase(const QList<QPoint> &);
    void paint(const QList<QPoint> &, int button, bool flip, const Attrs &original);
    std::pair<Screen *, QPoint> under_mouse() const;
    void follow(Screen *, QPoint, bool see_through);
    void nudge(QPoint by, bool colours, bool text);
    std::pair<Attrs, Text> with_floating(Screen *) const;
    void place(bool see_through = false, bool select = true);
    void stretch(QPoint);
    void select(Screen *, const Cells &);
    static QString describe(const Cells &);
    bool safe_to_discard(int n = -1);
    std::optional<std::pair<Loaded, QString>> ask_picture(bool browse = false);
    std::pair<Loaded, QString> opened(const QString &path, Picture, const QString &message);
    bool write(const QString &path, const Bytes &);
    bool write_bin(Screen *, const QString &name, bool ask);
    bool save_clip(int n);
    template <typename T> T *window(QPointer<QWidget> &kept);

    QWidget *body, *top, *panel, *row;
    QMenuBar *bar;
    Box *status_bar, *where, *strip, *plotting, *full;
    std::array<Box *, 6> places;                 // where the mouse is, in columns so that it stays still
    Said said = MESSAGE;                         // what kind of thing is in the status bar
    QString was;                                 // and what was there before a tip
    std::array<Box *, 3> edges;
    std::array<Line, 3> lines;
    std::array<QMap<char, Box *>, 3> clip_buttons;
    std::array<QList<Box *>, 3> clip_moves;
    Entry *name_box;
    Box *signed_mark, *lost, *used_label, *signed_label, *free_label, *slack_label, *view_button, *clear_button;
    Box *plotted_label, *safe_label, *most_label;
    Box *ghost_tick, *words_tick, *flash_ghost_tick, *keep_tick;
    std::array<Box *, 2> layer_buttons;
    QMap<QString, Box *> tool_buttons;
    std::array<Box *, 16> colour_boxes;
    std::array<Box *, 8> border_boxes;
    std::array<QImage, 2> warnings;
    QList<QGridLayout *> pairs;
    int strip_height = 0, top_height = 0, top_scale = 1, text_size = 0;
    double slope_w = 1, base_w = 0, slope_h = 1, base_h = 0;

    QList<std::shared_ptr<State>> undo_stack, redo_stack;
    std::optional<Drag> drag;                    // a drawing stroke in progress, see press()
    std::shared_ptr<State> clicked;              // how things were before the last one
    QList<QPoint> shape;                         // the squares of a line, rectangle or circle
    std::pair<std::shared_ptr<State>, int> drawn;            // how things were before it, and its selection
    std::optional<Band> band;                    // a selection drag in progress, see press()
    std::optional<Selection> selection;
    std::optional<Clip> clip;
    std::optional<Piece> floating;
    std::pair<Screen *, Mouse> dragged;
    Layer layer = PAPER, phase = PAPER;
    std::array<int, 4> colours{0, 7, 0, 0};      // by mouse button: palette index, 8-15 are BRIGHT
    bool keep = false;                           // leave each cell's own BRIGHT alone
    std::optional<QPoint> caret;                 // where typing goes
    int margin = 0;                              // and ENTER's column
    QString tool = "Pencil";
    std::shared_ptr<State> renaming;             // how things were before the name box was used
    QTimer flash_timer, used_timer;
    double due = 0;
    int used_times = 0;
    QPointer<Palette> palette;
    QPointer<QWidget> help_window, peek_window;
};
