/*
    SPDX-FileCopyrightText: 2026 Jessica Murthick
    SPDX-License-Identifier: GPL-2.0-only OR GPL-3.0-only
*/
#include "physicalkeyboard.h"

#include <QDir>
#include <QFile>

// The tests set LEGION_KEYBOARD_SYSFS to a made-up tree
static QString sysfs()
{
    return qEnvironmentVariable("LEGION_KEYBOARD_SYSFS", QStringLiteral("/sys/class/input"));
}

static QString read(const QString &path)
{
    QFile file(path);
    return file.open(QIODevice::ReadOnly) ? QString::fromLatin1(file.readAll()).trimmed() : QString();
}

static bool isRealKeyboard(const QString &dir)
{
    // The key bitmap is printed as 64-bit words, highest first
    const QStringList words = read(dir + QStringLiteral("/capabilities/key")).split(QLatin1Char(' '), Qt::SkipEmptyParts);
    if (words.isEmpty()) {
        return false;
    }
    constexpr quint64 Letters = (0x3ffull << 16) | (0x1ffull << 30) | (0x7full << 44); // KEY_Q..P, A..L, Z..M
    if ((words.last().toULongLong(nullptr, 16) & Letters) != Letters) {
        return false;
    }
    const QString bus = read(dir + QStringLiteral("/id/bustype"));
    const QString vendor = read(dir + QStringLiteral("/id/vendor"));
    const QString product = read(dir + QStringLiteral("/id/product"));
    const bool builtIn = bus == QLatin1String("0011"); // i8042
    const bool legionController = vendor == QLatin1String("17ef") && product.startsWith(QLatin1String("61"));
    const bool valveController = vendor == QLatin1String("28de");
    // Bluetooth keyboards also live under /devices/virtual, but in misc/uhid
    const bool made = QFileInfo(dir).canonicalFilePath().contains(QLatin1String("/devices/virtual/input/"));
    return !builtIn && !legionController && !valveController && !made;
}

PhysicalKeyboard::PhysicalKeyboard(QObject *parent)
    : QObject(parent)
{
    m_settle.setSingleShot(true);
    m_settle.setInterval(400);
    connect(&m_settle, &QTimer::timeout, this, &PhysicalKeyboard::scan);
    connect(&m_watcher, &QFileSystemWatcher::directoryChanged, &m_settle, qOverload<>(&QTimer::start));
    m_watcher.addPath(qEnvironmentVariable("LEGION_KEYBOARD_SYSFS", QStringLiteral("/dev/input")));
    scan();
}

void PhysicalKeyboard::scan()
{
    bool found = false;
    const QStringList devices = QDir(sysfs()).entryList({QStringLiteral("input*")}, QDir::Dirs | QDir::NoDotAndDotDot);
    for (const QString &device : devices) {
        found = found || isRealKeyboard(sysfs() + QLatin1Char('/') + device);
    }
    if (m_attached != found) {
        m_attached = found;
        Q_EMIT attachedChanged();
    }
}

#include "moc_physicalkeyboard.cpp"
