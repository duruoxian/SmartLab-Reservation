#include "WorkspaceApi.h"

#include <QDateTime>
#include <QFile>
#include <QTimeZone>
#include <QJSEngine>
#include <QPointer>
#include <QSaveFile>

WorkspaceApi::WorkspaceApi(ApiClient *api, QObject *parent) : QObject(parent), api_(api) {}

void WorkspaceApi::request(QObject *owner, const QString &method, const QString &path,
                           const QVariantMap &body, QJSValue callback) {
    if (!owner || !callback.isCallable())
        return;

    api_->send(method.toLatin1(), path, QJsonObject::fromVariantMap(body), true,
        [page = QPointer<QObject>(owner), callback = std::move(callback)](ApiResult result) mutable {
            if (!page || result.aborted)
                return;
            auto *engine = qjsEngine(page);
            if (!engine)
                return;
            callback.call({QJSValue(result.ok()), engine->toScriptValue(result.data.toVariant()),
                           QJSValue(result.message)});
        });
}

QString WorkspaceApi::readWorkbook(const QUrl &url) const {
    QFile file(url.toLocalFile());
    if (!file.open(QIODevice::ReadOnly) || file.size() > 2'000'000)
        return {};
    return QString::fromLatin1(file.readAll().toBase64());
}

QString WorkspaceApi::localDateTime(const QString &iso, const QString &zoneId) const {
    const QTimeZone zone(zoneId.toUtf8());
    const QDateTime date = QDateTime::fromString(iso, Qt::ISODate);
    return zone.isValid() && date.isValid()
            ? date.toTimeZone(zone).toString(QStringLiteral("yyyy-MM-dd HH:mm")) : QString();
}

QString WorkspaceApi::isoDateTime(const QString &day, const QString &clock, const QString &zoneId) const {
    const QTimeZone zone(zoneId.toUtf8());
    const QDate date = QDate::fromString(day, Qt::ISODate);
    const QTime time = QTime::fromString(clock, QStringLiteral("HH:mm"));
    if (!zone.isValid() || !date.isValid() || !time.isValid())
        return {};
    const QDateTime local(date, time, zone);
    return local.isValid() && local.date() == date && local.time() == time
            ? local.toUTC().toString(Qt::ISODate) : QString();
}

bool WorkspaceApi::saveCsv(const QUrl &url, const QString &csv) const {
    QSaveFile file(url.toLocalFile());
    if (!file.open(QIODevice::WriteOnly))
        return false;
    const auto bytes = QByteArray::fromHex("efbbbf") + csv.toUtf8();
    return file.write(bytes) == bytes.size() && file.commit();
}

