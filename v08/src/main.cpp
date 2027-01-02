#include "app.h"
#include <QApplication>
#include <QStyleFactory>
#include <QStyleHints>

int main(int argc, char **argv)
{
    // Everything is measured in real pixels, and the text is drawn by Windows itself
    qputenv("QT_ENABLE_HIGHDPI_SCALING", "0");
#ifdef Q_OS_WIN
    if (!qEnvironmentVariableIsSet("QT_QPA_PLATFORM"))
        qputenv("QT_QPA_PLATFORM", "windows:fontengine=gdi");
#endif
    QApplication qt(argc, argv);
    QApplication::setApplicationName("zxattr");
    QApplication::setQuitOnLastWindowClosed(false);
    if (QStyle *style = QStyleFactory::create("windowsvista"))
        QApplication::setStyle(style);
#if QT_VERSION >= QT_VERSION_CHECK(6, 8, 0)
    QApplication::styleHints()->setColorScheme(Qt::ColorScheme::Light);          // it has its own colours
#endif
    App app;
    app.show();
    return QApplication::exec();
}
