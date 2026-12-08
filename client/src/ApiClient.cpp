#include "ApiClient.h"

#include <QJsonDocument>
#include <QNetworkProxy>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <utility>

namespace {
QString networkErrorMessage(QNetworkReply::NetworkError err) {
    switch (err) {
    case QNetworkReply::TimeoutError:
    case QNetworkReply::OperationCanceledError:
        return QStringLiteral("请求超时，请检查网络连接后重试。");
    case QNetworkReply::SslHandshakeFailedError:
        return QStringLiteral("TLS/SSL 安全连接校验失败，请检查服务器证书配置。");
    case QNetworkReply::HostNotFoundError:
        return QStringLiteral("无法解析智约服务地址，请检查服务器配置。");
    default:
        return QStringLiteral("无法连接到智约服务，请确认后端已启动后重试。");
    }
}
}  // namespace

ApiClient::ApiClient(QUrl baseUrl, QObject *parent)
    : QObject(parent), baseUrl_(std::move(baseUrl)) {
    // API 目标是本机或实验室局域网服务：直连，禁用系统代理。
    // 否则 QNetworkAccessManager 走系统代理自动探测（WPAD），在配置了
    // 代理（如 Clash）的机器上首次请求会把 GUI 线程阻塞数十秒。
    network_.setProxy(QNetworkProxy::NoProxy);
}

ApiClient::~ApiClient() {
    ++sessionEpoch_;
    const auto replies = activeReplies_;
    activeReplies_.clear();
    for (QNetworkReply *reply : replies) {
        if (reply) {
            reply->disconnect(this);
            reply->abort();
        }
    }
}

void ApiClient::setToken(const QString &token) {
    token_ = token;
    ++sessionEpoch_;
}

void ApiClient::clearSessionAndAbort() {
    token_.clear();
    ++sessionEpoch_;
    const auto replies = activeReplies_;
    for (QNetworkReply *reply : replies) {
        if (reply)
            reply->abort();
    }
}

void ApiClient::sendLogout(const QString &bearerToken) {
    if (bearerToken.isEmpty())
        return;
    QNetworkRequest request(baseUrl_.resolved(QUrl(QStringLiteral("/api/auth/logout"))));
    request.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
    request.setRawHeader("Accept", "application/json");
    request.setAttribute(QNetworkRequest::RedirectPolicyAttribute, QNetworkRequest::ManualRedirectPolicy);
    request.setTransferTimeout(5000);
    request.setRawHeader("Authorization", "Bearer " + bearerToken.toUtf8());
    auto *reply = network_.sendCustomRequest(request, "POST", QByteArray("{}"));
    QObject::connect(reply, &QNetworkReply::finished, reply, &QObject::deleteLater);
}

void ApiClient::send(const QByteArray &method, const QString &path, const QJsonObject &body,
                     bool authenticated, Callback callback) {
    QNetworkRequest request(baseUrl_.resolved(QUrl(path)));
    request.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
    request.setRawHeader("Accept", "application/json");
    request.setAttribute(QNetworkRequest::RedirectPolicyAttribute, QNetworkRequest::ManualRedirectPolicy);
    request.setTransferTimeout(8000);
    if (authenticated && !token_.isEmpty())
        request.setRawHeader("Authorization", "Bearer " + token_.toUtf8());

    const quint64 epoch = sessionEpoch_;
    const QByteArray bytes = method == "GET" ? QByteArray() : QJsonDocument(body).toJson(QJsonDocument::Compact);
    auto *reply = network_.sendCustomRequest(request, method, bytes);
    activeReplies_.insert(reply);

    QObject::connect(reply, &QNetworkReply::finished, this,
                     [this, reply, authenticated, epoch, callback = std::move(callback)]() {
        activeReplies_.remove(reply);
        const auto netError = reply->error();
        const int status = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
        const auto rawBody = reply->readAll();
        const auto renewed = reply->rawHeader("X-SmartLab-Token");
        reply->deleteLater();

        if (authenticated && epoch != sessionEpoch_) {
            callback({0, {}, {}, true});
            return;
        }

        if (status == 0) {
            callback({0, networkErrorMessage(netError), {}, false});
            return;
        }

        const auto json = QJsonDocument::fromJson(rawBody);
        if (!json.isObject()) {
            callback({status == 200 ? 0 : status, QStringLiteral("服务返回了无法读取的数据。"), {}, false});
            return;
        }

        const auto object = json.object();
        const int code = status >= 200 && status < 300 ? object.value("code").toInt() : status;
        const QString msg = object.value("message").toString(QStringLiteral("请求未完成。"));
        const QJsonValue data = object.value("data");

        if (authenticated && epoch == sessionEpoch_ && !token_.isEmpty() && status != 401 && !renewed.isEmpty())
            token_ = QString::fromUtf8(renewed);

        if (authenticated && epoch == sessionEpoch_) {
            const bool disabled = (code == 403 && data.toObject().value("reason").toString() == QStringLiteral("account_disabled"));
            if (code == 401 || disabled)
                emit sessionExpired(msg);
        }

        callback({code, msg, data, false});
    });
}
