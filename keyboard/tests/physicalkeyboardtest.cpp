// SPDX-License-Identifier: GPL-3.0-only
// Which input devices count as a real keyboard, with a made-up /sys/class/input.
#include "physicalkeyboard.h"

#include <QDir>
#include <QTemporaryDir>
#include <QTest>

using namespace Qt::StringLiterals;

class PhysicalKeyboardTest : public QObject
{
    Q_OBJECT

    static void write(const QString &path, const QByteArray &text)
    {
        QDir().mkpath(QFileInfo(path).path());
        QFile file(path);
        QVERIFY(file.open(QIODevice::WriteOnly));
        file.write(text + '\n');
    }

    QTemporaryDir m_sysfs;

    void addDevice(const QByteArray &keys, const QByteArray &bus, const QByteArray &vendor, const QByteArray &product)
    {
        const QString dir = m_sysfs.filePath(u"input7"_s);
        write(dir + u"/capabilities/key"_s, keys);
        write(dir + u"/id/bustype"_s, bus);
        write(dir + u"/id/vendor"_s, vendor);
        write(dir + u"/id/product"_s, product);
    }

private Q_SLOTS:
    void initTestCase()
    {
        qputenv("LEGION_KEYBOARD_SYSFS", m_sysfs.path().toUtf8());
    }

    void cleanup()
    {
        QDir(m_sysfs.filePath(u"input7"_s)).removeRecursively();
    }

    void attached_data()
    {
        QTest::addColumn<QByteArray>("keys");
        QTest::addColumn<QByteArray>("bus");
        QTest::addColumn<QByteArray>("vendor");
        QTest::addColumn<QByteArray>("product");
        QTest::addColumn<bool>("real");
        const QByteArray all = "10000 7 ff9f207ac14057ff febeffdfffefffff fffffffffffffffe";
        QTest::newRow("USB keyboard") << all << QByteArray("0003") << QByteArray("046d") << QByteArray("c31c") << true;
        QTest::newRow("Bluetooth keyboard") << all << QByteArray("0005") << QByteArray("05ac") << QByteArray("0267") << true;
        QTest::newRow("built-in buttons") << all << QByteArray("0011") << QByteArray("0001") << QByteArray("0001") << false;
        QTest::newRow("Legion Go controller") << all << QByteArray("0003") << QByteArray("17ef") << QByteArray("6182") << false;
        QTest::newRow("Steam controller") << all << QByteArray("0003") << QByteArray("28de") << QByteArray("1205") << false;
        QTest::newRow("power button") << QByteArray("10000000000000 0") << QByteArray("0019") << QByteArray("0000") << QByteArray("0001") << false;
        QTest::newRow("no keys") << QByteArray() << QByteArray("0003") << QByteArray("046d") << QByteArray("c31c") << false;
    }

    void attached()
    {
        QFETCH(QByteArray, keys);
        QFETCH(QByteArray, bus);
        QFETCH(QByteArray, vendor);
        QFETCH(QByteArray, product);
        QFETCH(bool, real);
        addDevice(keys, bus, vendor, product);
        QCOMPARE(PhysicalKeyboard().attached(), real);
    }

    void noticesChanges()
    {
        PhysicalKeyboard keyboard;
        QVERIFY(!keyboard.attached());
        addDevice("fffffffffffffffe", "0003", "046d", "c31c");
        QTRY_VERIFY(keyboard.attached());
        cleanup();
        QTRY_VERIFY(!keyboard.attached());
    }
};

QTEST_GUILESS_MAIN(PhysicalKeyboardTest)
#include "physicalkeyboardtest.moc"
