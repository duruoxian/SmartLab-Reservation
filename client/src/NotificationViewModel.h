#pragma once

#include "ApiClient.h"

#include <QObject>
#include <QSet>
#include <QTimer>
#include <QVariantList>
#include <QVariantMap>

// M05 消息中心视图模型（F08）与侧栏未读数轮询。
// 后台轮询仅调用被动鉴权的 /api/notifications/unread-count，绝不自动重载列表；
// 列表仅在页面操作、筛选或点击刷新提示条时主动加载。
class NotificationViewModel : public QObject {
    Q_OBJECT
    Q_PROPERTY(QVariantList items READ items NOTIFY itemsChanged)
    Q_PROPERTY(int total READ total NOTIFY itemsChanged)
    Q_PROPERTY(int page READ page NOTIFY itemsChanged)
    Q_PROPERTY(int pageSize READ pageSize NOTIFY itemsChanged)
    Q_PROPERTY(bool hasMore READ hasMore NOTIFY itemsChanged)
    Q_PROPERTY(bool loading READ loading NOTIFY itemsChanged)
    Q_PROPERTY(QString readFilter READ readFilter NOTIFY itemsChanged)
    Q_PROPERTY(QString typeFilter READ typeFilter NOTIFY itemsChanged)
    Q_PROPERTY(int unreadCount READ unreadCount NOTIFY unreadChanged)
    Q_PROPERTY(bool hasNew READ hasNew NOTIFY unreadChanged)
    Q_PROPERTY(QVariantList actingIds READ actingIds NOTIFY activityChanged)
    Q_PROPERTY(bool markingAll READ markingAll NOTIFY activityChanged)
    Q_PROPERTY(bool publishing READ publishing NOTIFY activityChanged)
    Q_PROPERTY(QString message READ message NOTIFY messageChanged)
    Q_PROPERTY(bool error READ error NOTIFY messageChanged)

public:
    explicit NotificationViewModel(ApiClient *api, QObject *parent = nullptr);

    QVariantList items() const { return items_; }
    int total() const { return total_; }
    int page() const { return page_; }
    int pageSize() const { return kPageSize; }
    bool hasMore() const { return page_ * kPageSize < total_; }
    bool loading() const { return loading_; }
    QString readFilter() const { return readFilter_; }
    QString typeFilter() const { return typeFilter_; }
    int unreadCount() const { return unreadCount_; }
    bool hasNew() const { return latestId_ > seenLatestId_; }
    bool markingAll() const { return markingAll_; }
    bool publishing() const { return publishing_; }
    QString message() const { return message_; }
    bool error() const { return error_; }
    QVariantList actingIds() const;

    Q_INVOKABLE void start();
    Q_INVOKABLE void reset();
    Q_INVOKABLE void refreshUnread();
    Q_INVOKABLE void load(int page = 1, const QString &readFilter = QStringLiteral("all"),
                          const QString &typeFilter = {});
    Q_INVOKABLE void reload();
    Q_INVOKABLE void markRead(int id);
    Q_INVOKABLE void markAllRead();
    Q_INVOKABLE void remove(int id);
    Q_INVOKABLE void publishAnnouncement(const QString &title, const QString &content);
    Q_INVOKABLE void clearMessage();

signals:
    void itemsChanged();
    void unreadChanged();
    void activityChanged();
    void messageChanged();
    void announcementPublished();

private:
    void setMessage(const QString &message, bool error = false);
    void track(int id, bool present);
    void markItemRead(int id, const QString &readAt);
    static QString normalizeReadFilter(const QString &value);

    ApiClient *api_ = nullptr;
    QTimer timer_;
    static constexpr int kPageSize = 20;

    QVariantList items_;
    int total_ = 0;
    int page_ = 1;
    bool loading_ = false;
    QString readFilter_ = QStringLiteral("all");
    QString typeFilter_;

    int unreadCount_ = 0;
    int latestId_ = 0;
    int seenLatestId_ = 0;
    bool unreadInFlight_ = false;

    QSet<int> actingIds_;
    bool markingAll_ = false;
    bool publishing_ = false;
    QString message_;
    bool error_ = false;

    quint64 listSeq_ = 0;
    quint64 unreadSeq_ = 0;
    quint64 opSeq_ = 0;
};
