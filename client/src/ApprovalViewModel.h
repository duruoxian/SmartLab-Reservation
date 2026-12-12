#pragma once

#include "ApiClient.h"
#include <QObject>
#include <QSet>
#include <QVariantList>
#include <QVariantMap>

// M04 审批视图模型：待审批（F07）、实物待归还与违约记录三组分页列表。
// 三组列表各自持有独立请求序号；按 id 追踪审批/确认归还/解除的进行中状态。
// 与 UserViewModel 等共享同一 ApiClient；登出时由 main.cpp 调用 reset()。
class ApprovalViewModel : public QObject {
    Q_OBJECT
    Q_PROPERTY(QVariantList pendingItems READ pendingItems NOTIFY pendingChanged)
    Q_PROPERTY(int pendingTotal READ pendingTotal NOTIFY pendingChanged)
    Q_PROPERTY(int pendingPage READ pendingPage NOTIFY pendingChanged)
    Q_PROPERTY(int pageSize READ pageSize NOTIFY pendingChanged)
    Q_PROPERTY(bool pendingHasMore READ pendingHasMore NOTIFY pendingChanged)
    Q_PROPERTY(bool loadingPending READ loadingPending NOTIFY pendingChanged)
    Q_PROPERTY(QVariantMap pendingSummary READ pendingSummary NOTIFY pendingChanged)
    Q_PROPERTY(QVariantList custodyItems READ custodyItems NOTIFY custodyChanged)
    Q_PROPERTY(int custodyTotal READ custodyTotal NOTIFY custodyChanged)
    Q_PROPERTY(int custodyPage READ custodyPage NOTIFY custodyChanged)
    Q_PROPERTY(bool custodyHasMore READ custodyHasMore NOTIFY custodyChanged)
    Q_PROPERTY(bool loadingCustodies READ loadingCustodies NOTIFY custodyChanged)
    Q_PROPERTY(QVariantMap custodyCounts READ custodyCounts NOTIFY custodyChanged)
    Q_PROPERTY(QVariantList violations READ violations NOTIFY violationsChanged)
    Q_PROPERTY(int violationTotal READ violationTotal NOTIFY violationsChanged)
    Q_PROPERTY(int violationPage READ violationPage NOTIFY violationsChanged)
    Q_PROPERTY(bool violationHasMore READ violationHasMore NOTIFY violationsChanged)
    Q_PROPERTY(bool loadingViolations READ loadingViolations NOTIFY violationsChanged)
    Q_PROPERTY(QVariantList decidingIds READ decidingIds NOTIFY activityChanged)
    Q_PROPERTY(QVariantList confirmingIds READ confirmingIds NOTIFY activityChanged)
    Q_PROPERTY(QVariantList relievingIds READ relievingIds NOTIFY activityChanged)
    Q_PROPERTY(QString message READ message NOTIFY messageChanged)
    Q_PROPERTY(bool error READ error NOTIFY messageChanged)

public:
    explicit ApprovalViewModel(ApiClient *api, QObject *parent = nullptr);

    QVariantList pendingItems() const { return pendingItems_; }
    int pendingTotal() const { return pendingTotal_; }
    int pendingPage() const { return pendingPage_; }
    int pageSize() const { return kPageSize; }
    bool pendingHasMore() const { return pendingPage_ * kPageSize < pendingTotal_; }
    bool loadingPending() const { return loadingPending_; }
    QVariantMap pendingSummary() const { return pendingSummary_; }
    QVariantList custodyItems() const { return custodyItems_; }
    int custodyTotal() const { return custodyTotal_; }
    int custodyPage() const { return custodyPage_; }
    bool custodyHasMore() const { return custodyPage_ * kPageSize < custodyTotal_; }
    bool loadingCustodies() const { return loadingCustodies_; }
    QVariantMap custodyCounts() const { return custodyCounts_; }
    QVariantList violations() const { return violations_; }
    int violationTotal() const { return violationTotal_; }
    int violationPage() const { return violationPage_; }
    bool violationHasMore() const { return violationPage_ * kPageSize < violationTotal_; }
    bool loadingViolations() const { return loadingViolations_; }
    QString message() const { return message_; }
    bool error() const { return error_; }

    QVariantList decidingIds() const { return idList(decidingIds_); }
    QVariantList confirmingIds() const { return idList(confirmingIds_); }
    QVariantList relievingIds() const { return idList(relievingIds_); }

    Q_INVOKABLE void clearMessage();
    Q_INVOKABLE void reset();
    Q_INVOKABLE void loadPending(int page = 1);
    Q_INVOKABLE void loadCustodies(int page = 1, const QString &holdReason = QStringLiteral("all"));
    Q_INVOKABLE void loadViolations(int page = 1, const QString &userNo = {}, const QString &status = {},
                                    const QString &type = {}, const QString &from = {}, const QString &to = {});
    // 操作成功后按当前页与筛选条件重载三组列表。
    Q_INVOKABLE void refresh();
    Q_INVOKABLE void decide(int reservationId, const QString &decision, const QString &comment);
    Q_INVOKABLE void confirmReturn(int reservationId, const QString &receivedAt, const QString &conditionNote);
    Q_INVOKABLE void relieve(int violationId, const QString &reason);

signals:
    void pendingChanged();
    void custodyChanged();
    void violationsChanged();
    void activityChanged();
    void messageChanged();

private:
    static QVariantList idList(const QSet<int> &ids) {
        QVariantList list;
        list.reserve(ids.size());
        for (int id : ids)
            list.append(id);
        return list;
    }
    void setMessage(const QString &message, bool error = false);
    void track(QSet<int> &ids, int id, bool present);

    ApiClient *api_ = nullptr;
    static constexpr int kPageSize = 10;

    QVariantList pendingItems_;
    QVariantMap pendingSummary_;
    int pendingTotal_ = 0;
    int pendingPage_ = 1;
    bool loadingPending_ = false;
    quint64 pendingSeq_ = 0;

    QVariantList custodyItems_;
    QVariantMap custodyCounts_;
    QString custodyFilter_ = QStringLiteral("all");
    int custodyTotal_ = 0;
    int custodyPage_ = 1;
    bool loadingCustodies_ = false;
    quint64 custodySeq_ = 0;

    QVariantList violations_;
    QString violationUserNo_;
    QString violationStatus_;
    QString violationType_;
    QString violationFrom_;
    QString violationTo_;
    int violationTotal_ = 0;
    int violationPage_ = 1;
    bool loadingViolations_ = false;
    quint64 violationsSeq_ = 0;

    QSet<int> decidingIds_;
    QSet<int> confirmingIds_;
    QSet<int> relievingIds_;
    QString message_;
    bool error_ = false;
};
