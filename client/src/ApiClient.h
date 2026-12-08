#pragma once

#include <QJsonArray>
#include <QJsonObject>
#include <QJsonValue>
#include <QNetworkAccessManager>
#include <QObject>
#include <QSet>
#include <QUrl>
#include <functional>

class QNetworkReply;

struct ApiResult {
    int code = 0;
    QString message;
    QJsonValue data;
    bool aborted = false;

    bool ok() const { return !aborted && code == 200; }
};

class ApiClient : public QObject {
    Q_OBJECT

public:
    using Callback = std::function<void(ApiResult)>;

    explicit ApiClient(QUrl baseUrl, QObject *parent = nullptr);
    ~ApiClient() override;

    QString token() const { return token_; }
    quint64 sessionEpoch() const { return sessionEpoch_; }

    void setToken(const QString &token);
    void clearSessionAndAbort();
    void send(const QByteArray &method, const QString &path, const QJsonObject &body,
              bool authenticated, Callback callback);
    void sendLogout(const QString &bearerToken);

signals:
    void sessionExpired(const QString &message);

private:
    QUrl baseUrl_;
    QString token_;
    quint64 sessionEpoch_ = 0;
    QNetworkAccessManager network_;
    QSet<QNetworkReply *> activeReplies_;
};
