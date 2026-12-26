#pragma once

#include "ApiClient.h"
#include <QJSValue>
#include <QVariantMap>

class WorkspaceApi : public QObject {
    Q_OBJECT

public:
    explicit WorkspaceApi(ApiClient *api, QObject *parent = nullptr);
    Q_INVOKABLE void request(QObject *owner, const QString &method, const QString &path,
                             const QVariantMap &body, QJSValue callback);
    Q_INVOKABLE QString readWorkbook(const QUrl &url) const;
    Q_INVOKABLE QString localPath(const QUrl &url) const { return url.toLocalFile(); }
    Q_INVOKABLE QString localDateTime(const QString &iso, const QString &zoneId) const;
    Q_INVOKABLE QString isoDateTime(const QString &date, const QString &time, const QString &zoneId) const;
    Q_INVOKABLE bool saveCsv(const QUrl &url, const QString &csv) const;

private:
    ApiClient *api_;
};

