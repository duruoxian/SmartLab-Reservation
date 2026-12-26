#include "NotificationViewModel.h"

#include <QJsonArray>
#include <QJsonObject>
#include <QUrlQuery>

NotificationViewModel::NotificationViewModel(ApiClient *api, QObject *parent)
    : QObject(parent), api_(api) {
    timer_.setInterval(60000);
    timer_.setSingleShot(false);
    connect(&timer_, &QTimer::timeout, this, &NotificationViewModel::refreshUnread);
}

QVariantList NotificationViewModel::actingIds() const {
    QVariantList list;
    list.reserve(actingIds_.size());
    for (int id : actingIds_)
        list.append(id);
    return list;
}

void NotificationViewModel::setMessage(const QString &message, bool error) {
    message_ = message;
    error_ = error;
    emit messageChanged();
}

void NotificationViewModel::clearMessage() {
    setMessage({});
}

void NotificationViewModel::track(int id, bool present) {
    if (present)
        actingIds_.insert(id);
    else
        actingIds_.remove(id);
    emit activityChanged();
}

void NotificationViewModel::markItemRead(int id, const QString &readAt) {
    bool updated = false;
    for (auto &entry : items_) {
        auto map = entry.toMap();
        if (map.value(QStringLiteral("id")).toInt() == id) {
            map.insert(QStringLiteral("is_read"), true);
            map.insert(QStringLiteral("read_at"), readAt.isEmpty() ? QVariant() : QVariant(readAt));
            entry = map;
            updated = true;
            break;
        }
    }
    if (updated)
        emit itemsChanged();
}

QString NotificationViewModel::normalizeReadFilter(const QString &value) {
    const QString normalized = value.trimmed();
    if (normalized == QStringLiteral("unread") || normalized == QStringLiteral("read"))
        return normalized;
    return QStringLiteral("all");
}

void NotificationViewModel::start() {
    if (timer_.isActive())
        return;
    refreshUnread();
    timer_.start();
}

void NotificationViewModel::reset() {
    timer_.stop();
    ++listSeq_;
    ++unreadSeq_;
    ++opSeq_;
    unreadInFlight_ = false;
    items_.clear();
    total_ = 0;
    page_ = 1;
    loading_ = false;
    readFilter_ = QStringLiteral("all");
    typeFilter_.clear();
    unreadCount_ = 0;
    latestId_ = 0;
    seenLatestId_ = 0;
    actingIds_.clear();
    markingAll_ = false;
    publishing_ = false;
    message_.clear();
    error_ = false;
    emit itemsChanged();
    emit unreadChanged();
    emit activityChanged();
    emit messageChanged();
}

void NotificationViewModel::refreshUnread() {
    if (api_->token().isEmpty() || unreadInFlight_)
        return;
    const quint64 seq = ++unreadSeq_;
    unreadInFlight_ = true;
    api_->send("GET", QStringLiteral("/api/notifications/unread-count"), {}, true,
               [this, seq](const ApiResult &result) {
        if (seq != unreadSeq_)
            return;
        unreadInFlight_ = false;
        // 轮询的网络错误与 5xx 静默忽略；401/403 已由 ApiClient 发出 sessionExpired。
        if (result.aborted || !result.ok())
            return;
        const auto data = result.data.toObject();
        const int unread = data.value(QStringLiteral("unread_count")).toInt(0);
        const int latest = data.value(QStringLiteral("latest_id")).toInt(0);
        const bool changed = unread != unreadCount_ || latest != latestId_;
        unreadCount_ = unread;
        latestId_ = latest;
        if (changed)
            emit unreadChanged();
    });
}

void NotificationViewModel::load(int page, const QString &readFilter, const QString &typeFilter) {
    const int targetPage = page > 0 ? page : 1;
    readFilter_ = normalizeReadFilter(readFilter);
    const QString normalizedType = typeFilter.trimmed();
    if (normalizedType == QStringLiteral("reservation") || normalizedType == QStringLiteral("violation")
            || normalizedType == QStringLiteral("custody") || normalizedType == QStringLiteral("announcement"))
        typeFilter_ = normalizedType;
    else
        typeFilter_.clear();

    const quint64 seq = ++listSeq_;
    loading_ = true;
    emit itemsChanged();

    QUrlQuery query;
    query.addQueryItem(QStringLiteral("page"), QString::number(targetPage));
    query.addQueryItem(QStringLiteral("page_size"), QString::number(kPageSize));
    if (readFilter_ == QStringLiteral("unread"))
        query.addQueryItem(QStringLiteral("is_read"), QStringLiteral("false"));
    else if (readFilter_ == QStringLiteral("read"))
        query.addQueryItem(QStringLiteral("is_read"), QStringLiteral("true"));
    if (!typeFilter_.isEmpty())
        query.addQueryItem(QStringLiteral("type"), typeFilter_);

    api_->send("GET", QStringLiteral("/api/notifications?") + query.toString(QUrl::FullyEncoded),
               {}, true, [this, seq](const ApiResult &result) {
        if (seq != listSeq_)
            return;
        loading_ = false;
        emit itemsChanged();
        if (result.aborted)
            return;
        if (!result.ok()) {
            setMessage(result.message, true);
            return;
        }
        const auto data = result.data.toObject();
        items_ = data.value(QStringLiteral("items")).toArray().toVariantList();
        total_ = data.value(QStringLiteral("total")).toInt(0);
        page_ = data.value(QStringLiteral("page")).toInt(1);
        const int unread = data.value(QStringLiteral("unread_count")).toInt(0);
        const int latest = data.value(QStringLiteral("latest_id")).toInt(0);
        const bool unreadChangedNow = unread != unreadCount_ || latest != latestId_
                                      || latest != seenLatestId_;
        unreadCount_ = unread;
        latestId_ = latest;
        seenLatestId_ = latest;
        emit itemsChanged();
        if (unreadChangedNow)
            emit unreadChanged();
        if (items_.isEmpty() && page_ > 1)
            load(page_ - 1, readFilter_, typeFilter_);
    });
}

void NotificationViewModel::reload() {
    load(page_, readFilter_, typeFilter_);
}

void NotificationViewModel::markRead(int id) {
    if (id <= 0 || actingIds_.contains(id))
        return;
    const quint64 seq = opSeq_;
    track(id, true);
    api_->send("PUT", QStringLiteral("/api/notifications/%1/read").arg(id), {}, true,
               [this, id, seq](const ApiResult &result) {
        if (seq != opSeq_)
            return;
        track(id, false);
        if (result.aborted)
            return;
        if (!result.ok()) {
            setMessage(result.message, true);
            if (result.code == 404)
                reload();
            return;
        }
        const auto data = result.data.toObject();
        const auto notification = data.value(QStringLiteral("notification")).toObject();
        markItemRead(id, notification.value(QStringLiteral("read_at")).toString());
        unreadCount_ = data.value(QStringLiteral("unread_count")).toInt(unreadCount_);
        emit unreadChanged();
        if (readFilter_ == QStringLiteral("unread"))
            reload();
    });
}

void NotificationViewModel::markAllRead() {
    if (markingAll_)
        return;
    const quint64 seq = opSeq_;
    markingAll_ = true;
    emit activityChanged();
    api_->send("PUT", QStringLiteral("/api/notifications/read-all"), {}, true,
               [this, seq](const ApiResult &result) {
        if (seq != opSeq_)
            return;
        markingAll_ = false;
        emit activityChanged();
        if (result.aborted)
            return;
        if (!result.ok()) {
            setMessage(result.message, true);
            return;
        }
        unreadCount_ = 0;
        emit unreadChanged();
        setMessage(QStringLiteral("已全部标为已读。"));
        reload();
    });
}

void NotificationViewModel::remove(int id) {
    if (id <= 0 || actingIds_.contains(id))
        return;
    const quint64 seq = opSeq_;
    track(id, true);
    api_->send("DELETE", QStringLiteral("/api/notifications/%1").arg(id), {}, true,
               [this, id, seq](const ApiResult &result) {
        if (seq != opSeq_)
            return;
        track(id, false);
        if (result.aborted)
            return;
        if (!result.ok()) {
            setMessage(result.message, true);
            if (result.code == 404)
                reload();
            return;
        }
        const auto data = result.data.toObject();
        unreadCount_ = data.value(QStringLiteral("unread_count")).toInt(0);
        emit unreadChanged();
        setMessage(QStringLiteral("消息已删除。"));
        reload();
    });
}

void NotificationViewModel::publishAnnouncement(const QString &title, const QString &content) {
    const QString trimmedTitle = title.trimmed();
    const QString trimmedContent = content.trimmed();
    if (publishing_ || trimmedTitle.isEmpty() || trimmedContent.isEmpty())
        return;
    const quint64 seq = opSeq_;
    publishing_ = true;
    emit activityChanged();
    const QJsonObject body{
        {QStringLiteral("title"), trimmedTitle},
        {QStringLiteral("content"), trimmedContent},
    };
    api_->send("POST", QStringLiteral("/api/admin/announcements"), body, true,
               [this, seq](const ApiResult &result) {
        if (seq != opSeq_)
            return;
        publishing_ = false;
        emit activityChanged();
        if (result.aborted)
            return;
        if (!result.ok()) {
            setMessage(result.message, true);
            return;
        }
        setMessage(result.message.isEmpty()
                       ? QStringLiteral("公告已发布，约 1 分钟内送达。") : result.message);
        emit announcementPublished();
    });
}
