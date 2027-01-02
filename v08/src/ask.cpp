// This is the only part that talks to Windows directly, as its names clash with ours.
#include "ask.h"
#include <QFileDialog>
#include <QFontMetrics>
#include <QHash>
#include <QPainter>
#include <QPalette>
#include <QMessageBox>
#ifdef Q_OS_WIN
#include <windows.h>
#endif

std::function<QVariant(const QString &, const QString &)> ask::tester;

#ifdef Q_OS_WIN
static int message(QWidget *parent, const QString &words, UINT kind)
{
    return MessageBoxW(reinterpret_cast<HWND>(parent->window()->winId()), reinterpret_cast<LPCWSTR>(words.utf16()),
                       L"zxattr", kind);
}
bool ask::sure(QWidget *w, const QString &words, bool warning)
{
    if (tester)
        return tester("sure", words).toBool();
    return message(w, words, MB_YESNO | (warning ? MB_ICONWARNING | MB_DEFBUTTON2 : MB_ICONQUESTION)) == IDYES;
}
int ask::save_changes(QWidget *w, const QString &words)
{
    if (tester)
        return tester("save", words).toInt();
    const int answer = message(w, words, MB_YESNOCANCEL | MB_ICONQUESTION);
    return answer == IDYES ? YES : answer == IDNO ? NO : CANCEL;
}
bool ask::go_on(QWidget *w, const QString &words)
{
    return tester ? tester("go on", words).toBool() : message(w, words, MB_OKCANCEL | MB_ICONWARNING) == IDOK;
}
void ask::error(QWidget *w, const QString &words)
{
    if (tester)
        tester("error", words);
    else
        message(w, words, MB_OK | MB_ICONERROR);
}
#else
bool ask::sure(QWidget *w, const QString &words, bool warning)
{
    if (tester)
        return tester("sure", words).toBool();
    return (warning ? QMessageBox::warning(w, "zxattr", words, QMessageBox::Yes | QMessageBox::No, QMessageBox::No)
                    : QMessageBox::question(w, "zxattr", words)) == QMessageBox::Yes;
}
int ask::save_changes(QWidget *w, const QString &words)
{
    if (tester)
        return tester("save", words).toInt();
    const auto answer = QMessageBox::question(w, "zxattr", words,
                                              QMessageBox::Yes | QMessageBox::No | QMessageBox::Cancel);
    return answer == QMessageBox::Yes ? YES : answer == QMessageBox::No ? NO : CANCEL;
}
bool ask::go_on(QWidget *w, const QString &words)
{
    return tester ? tester("go on", words).toBool()
                  : QMessageBox::warning(w, "zxattr", words, QMessageBox::Ok | QMessageBox::Cancel) == QMessageBox::Ok;
}
void ask::error(QWidget *w, const QString &words)
{
    if (tester)
        tester("error", words);
    else
        QMessageBox::critical(w, "zxattr", words);
}
#endif

QString ask::open(QWidget *w, const QString &folder, const QString &kinds)
{
    return tester ? tester("open", "").toString() : QFileDialog::getOpenFileName(w, "Open", folder, kinds);
}
QStringList ask::open_some(QWidget *w, const QString &folder, const QString &kinds)
{
    return tester ? tester("open some", "").toStringList() : QFileDialog::getOpenFileNames(w, "Open", folder, kinds);
}
QString ask::save(QWidget *w, const QString &folder, const QString &name, const QString &kinds)
{
    return tester ? tester("save as", name).toString()
                  : QFileDialog::getSaveFileName(w, "Save As", folder.isEmpty() ? name : folder + "/" + name, kinds);
}
QString ask::folder(QWidget *w, const QString &from)
{
    return tester ? tester("folder", from).toString() : QFileDialog::getExistingDirectory(w, "Select Folder", from);
}

#ifdef Q_OS_WIN
struct Sizes {
    Line line;
    QHash<char16_t, int> wide;
};

static Sizes &sizes(const QFont &font, const QString &words)
{
    static QHash<QString, Sizes> kept;
    const QString key = font.key();
    const bool first = !kept.contains(key);
    Sizes &all = kept[key];
    bool whole = !first;
    for (const QChar c : words)
        whole = whole && all.wide.contains(c.unicode());
    if (whole)
        return all;
    const HDC dc = GetDC(nullptr);
    const QString family = font.family();
    const HFONT f = CreateFontW(-font.pixelSize(), 0, 0, 0, font.bold() ? FW_BOLD : FW_NORMAL, 0, 0, 0,
                                DEFAULT_CHARSET, OUT_TT_PRECIS, CLIP_DEFAULT_PRECIS, DEFAULT_QUALITY,
                                VARIABLE_PITCH | FF_DONTCARE, reinterpret_cast<LPCWSTR>(family.utf16()));
    const HGDIOBJ old = SelectObject(dc, f);
    TEXTMETRICW m;
    GetTextMetricsW(dc, &m);
    all.line = {int(m.tmHeight), int(m.tmAscent)};
    for (const QChar c : words)
        if (const wchar_t one = c.unicode(); !all.wide.contains(c.unicode())) {
            SIZE size{};
            GetTextExtentPoint32W(dc, &one, 1, &size);
            all.wide[c.unicode()] = size.cx;
        }
    SelectObject(dc, old);
    DeleteObject(f);
    ReleaseDC(nullptr, dc);
    return all;
}

Line line_of(const QFont &font) { return sizes(font, {}).line; }

int width_of(const QFont &font, const QString &words)
{
    const Sizes &all = sizes(font, words);
    int w = 0;
    for (const QChar c : words)
        w += all.wide[c.unicode()];
    return w;
}

void write(QPainter &p, const QFont &font, int x, int baseline, const QString &words)
{
    const Sizes &all = sizes(font, words);
    p.setFont(font);
    for (const QChar c : words) {
        if (c != ' ')
            p.drawText(x, baseline, c);
        x += all.wide[c.unicode()];
    }
}
#else
Line line_of(const QFont &font)
{
    const QFontMetrics m(font);
    return {m.height(), m.ascent()};
}

int width_of(const QFont &font, const QString &words) { return QFontMetrics(font).horizontalAdvance(words); }

void write(QPainter &p, const QFont &font, int x, int baseline, const QString &words)
{
    p.setFont(font);
    p.drawText(x, baseline, words);
}
#endif

void chosen_colours(QPalette &p)
{
#ifdef Q_OS_WIN
    const COLORREF back = GetSysColor(COLOR_HIGHLIGHT), fore = GetSysColor(COLOR_HIGHLIGHTTEXT);
    p.setColor(QPalette::Highlight, QColor(GetRValue(back), GetGValue(back), GetBValue(back)));
    p.setColor(QPalette::HighlightedText, QColor(GetRValue(fore), GetGValue(fore), GetBValue(fore)));
#else
    for (const auto role : {QPalette::Highlight, QPalette::HighlightedText})
        p.setColor(role, p.color(QPalette::Active, role));
#endif
}
