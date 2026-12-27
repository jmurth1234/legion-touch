// SPDX-License-Identifier: GPL-3.0-only
// Which programs count as games, for which word prediction makes room.
#include "games.h"

#include <QTest>

using namespace Qt::StringLiterals;

class GamesTest : public QObject
{
    Q_OBJECT

private Q_SLOTS:
    void command_data()
    {
        QTest::addColumn<QByteArrayList>("command");
        QTest::addColumn<QByteArray>("name");
        QTest::addColumn<bool>("game");
        QTest::newRow("steam") << QByteArrayList{"/home/me/reaper", "SteamLaunch", "AppId=440", "--", "game.sh"} << QByteArray("reaper") << true;
        QTest::newRow("lutris") << QByteArrayList{"python3", "/usr/share/lutris/bin/lutris-wrapper", "Game"} << QByteArray("python3") << true;
        QTest::newRow("lutris with a title") << QByteArrayList{"lutris-wrapper: My game"} << QByteArray("lutris-wrapper:") << true;
        QTest::newRow("windows") << QByteArrayList{"Z:\\games\\Game.EXE"} << QByteArray("Game.EXE") << true;
        QTest::newRow("wine's notepad") << QByteArrayList{"C:\\windows\\system32\\notepad.exe", "a.txt"} << QByteArray("notepad.exe") << false;
        QTest::newRow("wine") << QByteArrayList{"C:\\windows\\system32\\services.exe"} << QByteArray("services.exe") << false;
        QTest::newRow("gamescope") << QByteArrayList{"gamescope", "-f"} << QByteArray("gamescope-wl\n") << true;
        QTest::newRow("steam itself") << QByteArrayList{"/usr/bin/steam"} << QByteArray("steam") << false;
        QTest::newRow("editor") << QByteArrayList{"kate", "lutris-wrapper.txt"} << QByteArray("kate") << false;
        QTest::newRow("kernel thread") << QByteArrayList{""} << QByteArray("kworker/0:1") << false;
    }

    void command()
    {
        QFETCH(QByteArrayList, command);
        QFETCH(QByteArray, name);
        QTEST(Games::isCommand(command, name), "game");
    }

    void unit_data()
    {
        QTest::addColumn<QString>("unit");
        QTest::addColumn<QString>("app");
        QTest::newRow("service") << u"app-org.kde.kpat@1a2b.service"_s << u"org.kde.kpat"_s;
        QTest::newRow("scope") << u"app-supertux2-1234.scope"_s << u"supertux2"_s;
        QTest::newRow("flatpak") << u"app-flatpak-org.supertuxkart.SuperTuxKart-99.scope"_s << u"org.supertuxkart.SuperTuxKart"_s;
        QTest::newRow("escaped") << u"app-my\\x2dgame@1.service"_s << u"my-game"_s;
        QTest::newRow("slice") << u"app-graphical.slice"_s << QString();
    }

    void unit()
    {
        QFETCH(QString, unit);
        QTEST(Games::appOfUnit(unit), "app");
    }

    void app_data()
    {
        QTest::addColumn<QString>("entry");
        QTest::addColumn<bool>("game");
        const QString game = u"[Desktop Entry]\nExec=game\nCategories=Game;ActionGame;\n"_s;
        for (const char *id : {"supertux2", "witchblast", "org.kde.kpat"}) {
            QTest::newRow(id) << game << true;
        }
        for (const char *id : {"steam", "com.valvesoftware.Steam", "net.lutris.Lutris", "com.heroicgameslauncher.hgl", "itch", "io.itch.itch",
                               "org.prismlauncher.PrismLauncher", "page.kramo.Cartridges"}) {
            QTest::newRow(id) << game << false;
        }
        QTest::newRow("org.kde.dolphin") << u"Exec=dolphin\nCategories=Qt;KDE;System;\n"_s << false;
        QTest::newRow("Shortcut of Steam") << u"Exec=steam steam://rungameid/440\nCategories=Game;\n"_s << false; // the game has a unit of its own
        QTest::newRow("not installed") << QString() << false;
    }

    void app()
    {
        QFETCH(QString, entry);
        QTEST(Games::isApp(QString::fromLatin1(QTest::currentDataTag()), entry), "game");
    }
};

QTEST_GUILESS_MAIN(GamesTest)
#include "gamestest.moc"
