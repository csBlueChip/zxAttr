// Questions, and choosing files. Windows' own boxes, on Windows
#pragma once
#include <QString>
#include <QStringList>
#include <QVariant>
#include <functional>

class QFont;
class QPainter;
class QPalette;
class QWidget;

namespace ask {
enum { NO, YES, CANCEL };
bool sure(QWidget *, const QString &, bool warning = false);                 // Yes or No
int save_changes(QWidget *, const QString &);    // Yes, No or Cancel
bool go_on(QWidget *, const QString &);          // OK or Cancel
void error(QWidget *, const QString &);
QString open(QWidget *, const QString &folder, const QString &kinds);
QStringList open_some(QWidget *, const QString &folder, const QString &kinds);
QString save(QWidget *, const QString &folder, const QString &name, const QString &kinds);
QString folder(QWidget *, const QString &);
extern std::function<QVariant(const QString &kind, const QString &words)> tester;   // answers instead
}

// Text, measured and set as Windows' own programs do it: Qt's idea of it is a little different
struct Line { int height, ascent; };                    // ascent: how much is over the baseline
Line line_of(const QFont &);
int width_of(const QFont &, const QString &);
void write(QPainter &, const QFont &, int x, int baseline, const QString &);
void chosen_colours(QPalette &);                        // what is selected, in Windows' own colours
