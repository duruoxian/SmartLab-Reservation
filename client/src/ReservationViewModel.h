#pragma once

#include "ApiClient.h"
#include <QObject>
#include <QSet>
#include <QVariantList>
#include <QVariantMap>

// M03 预约视图模型：草稿（F04 → F05）、提交（幂等 request_key）、我的预约列表与自助取消。
// 与 UserViewModel/EquipmentViewModel 共享同一 ApiClient；登出时由 main.cpp 调用 reset()。
class ReservationViewModel : public QObject {
    Q_OBJECT
    Q_PROPERTY(QVariantMap draft READ draft NOTIFY draftChanged)
    Q_PROPERTY(bool submitting READ submitting NOTIFY submittingChanged)
    Q_PROPERTY(bool loadingList READ loadingList NOTIFY loadingListChanged)
    Q_PROPERTY(QVariantList reservations READ reservations NOTIFY reservationsChanged)
    Q_PROPERTY(int total READ total NOTIFY reservationsChanged)
    Q_PROPERTY(int page READ page NOTIFY reservationsChanged)
    Q_PROPERTY(int pageSize READ pageSize NOTIFY reservationsChanged)
    Q_PROPERTY(bool hasMore READ hasMore NOTIFY reservationsChanged)
    Q_PROPERTY(QVariantMap statusCounts READ statusCounts NOTIFY reservationsChanged)
    Q_PROPERTY(QVariantList actingIds READ actingIds NOTIFY reservationsChanged)
    Q_PROPERTY(QString message READ message NOTIFY messageChanged)
    Q_PROPERTY(bool error READ error NOTIFY messageChanged)

public:
    explicit ReservationViewModel(ApiClient *api, QObject *parent = nullptr);

    QVariantMap draft() const { return draft_; }
    bool submitting() const { return submitting_; }
    bool loadingList() const { return loadingList_; }
    QVariantList reservations() const { return reservations_; }
    int total() const { return total_; }
    int page() const { return page_; }
    int pageSize() const { return pageSize_; }
    bool hasMore() const { return page_ * pageSize_ < total_; }
    QVariantMap statusCounts() const { return statusCounts_; }
    // 统一按 id 追踪取消/签到/归还的进行中状态，防止同一预约并发操作。
    QVariantList actingIds() const {
        QVariantList ids;
        ids.reserve(actingIds_.size());
        for (int id : actingIds_)
            ids.append(id);
        return ids;
    }
    QString message() const { return message_; }
    bool error() const { return error_; }

    Q_INVOKABLE void clearMessage();
    Q_INVOKABLE void reset();
    // F04 选定连续可用槽位后构建草稿并跳转 F05。
    Q_INVOKABLE void prepareDraft(int equipmentId, const QString &equipmentCode,
                                  const QString &equipmentName, const QString &labName,
                                  const QString &date, const QString &startTime, const QString &endTime);
    Q_INVOKABLE void clearDraft();
    Q_INVOKABLE void submitReservation(const QString &purpose);
    Q_INVOKABLE void loadMyReservations(int page = 1, const QString &status = {});
    Q_INVOKABLE void cancelReservation(int reservationId, const QString &reason = {});
    // M04：窗口内签到（approved -> in_use）与归还（in_use -> completed，须填设备状况）。
    Q_INVOKABLE void checkIn(int reservationId);
    Q_INVOKABLE void returnReservation(int reservationId, const QString &conditionNote);

signals:
    void draftChanged();
    void submittingChanged();
    void loadingListChanged();
    void reservationsChanged();
    void messageChanged();
    void submitted(const QVariantMap &reservation);
    void cancelled(int reservationId);
    void checkedIn(int reservationId);
    void returned(int reservationId);
    void conflictOccurred(const QString &reason);

private:
    void setMessage(const QString &message, bool error = false);
    void clearPendingKey();
    QString frozenSuffix(const ApiResult &result) const;
    void finishUsage(int reservationId, const ApiResult &result, const QString &successMessage);

    ApiClient *api_ = nullptr;
    QVariantMap draft_;
    QVariantList reservations_;
    QVariantMap statusCounts_;
    int total_ = 0;
    int page_ = 1;
    int pageSize_ = 10;
    // 网络超时（code==0）时保留 request_key 复用，保证重试命中后端幂等。
    QString pendingKey_;
    QString pendingFingerprint_;
    QString lastStatus_;
    QSet<int> actingIds_;
    bool submitting_ = false;
    bool loadingList_ = false;
    QString message_;
    bool error_ = false;
    quint64 listSeq_ = 0;
};
