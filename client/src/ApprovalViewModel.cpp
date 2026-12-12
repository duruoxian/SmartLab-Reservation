#include "ApprovalViewModel.h"

#include <QUrlQuery>

ApprovalViewModel::ApprovalViewModel(ApiClient *api, QObject *parent) : QObject(parent), api_(api) {}

void ApprovalViewModel::setMessage(const QString &message, bool error) {
    message_ = message;
    error_ = error;
    emit messageChanged();
}

void ApprovalViewModel::clearMessage() {
    setMessage({});
}

void ApprovalViewModel::track(QSet<int> &ids, int id, bool present) {
    if (present)
        ids.insert(id);
    else
        ids.remove(id);
    emit activityChanged();
}

void ApprovalViewModel::reset() {
    ++pendingSeq_;
    ++custodySeq_;
    ++violationsSeq_;
    pendingItems_.clear();
    pendingSummary_.clear();
    pendingTotal_ = 0;
    pendingPage_ = 1;
    loadingPending_ = false;
    custodyItems_.clear();
    custodyCounts_.clear();
    custodyFilter_ = QStringLiteral("all");
    custodyTotal_ = 0;
    custodyPage_ = 1;
    loadingCustodies_ = false;
    violations_.clear();
    violationUserNo_.clear();
    violationStatus_.clear();
    violationType_.clear();
    violationFrom_.clear();
    violationTo_.clear();
    violationTotal_ = 0;
    violationPage_ = 1;
    loadingViolations_ = false;
    decidingIds_.clear();
    confirmingIds_.clear();
    relievingIds_.clear();
    emit pendingChanged();
    emit custodyChanged();
    emit violationsChanged();
    emit activityChanged();
    clearMessage();
}

void ApprovalViewModel::loadPending(int page) {
    const quint64 seq = ++pendingSeq_;
    loadingPending_ = true;
    emit pendingChanged();

    QUrlQuery query;
    query.addQueryItem("page", QString::number(page > 0 ? page : 1));
    query.addQueryItem("page_size", QString::number(kPageSize));
    api_->send("GET", "/api/admin/reservations/pending?" + query.toString(QUrl::FullyEncoded), {}, true,
               [this, seq](const ApiResult &result) {
        if (seq != pendingSeq_)
            return;
        loadingPending_ = false;
        emit pendingChanged();
        if (result.aborted)
            return;
        if (!result.ok()) {
            setMessage(result.message, true);
            return;
        }
        const auto data = result.data.toObject();
        pendingItems_ = data.value("items").toArray().toVariantList();
        pendingTotal_ = data.value("total").toInt(0);
        pendingPage_ = data.value("page").toInt(1);
        pendingSummary_ = data.value("summary").toObject().toVariantMap();
        emit pendingChanged();
        // 空页但有总数：回退到最后一页。
        if (pendingItems_.isEmpty() && pendingPage_ > 1 && pendingTotal_ > 0)
            loadPending((pendingTotal_ + kPageSize - 1) / kPageSize);
    });
}

void ApprovalViewModel::loadCustodies(int page, const QString &holdReason) {
    const quint64 seq = ++custodySeq_;
    loadingCustodies_ = true;
    custodyFilter_ = holdReason.trimmed().isEmpty() ? QStringLiteral("all") : holdReason.trimmed();
    emit custodyChanged();

    QUrlQuery query;
    query.addQueryItem("hold_reason", custodyFilter_);
    query.addQueryItem("page", QString::number(page > 0 ? page : 1));
    query.addQueryItem("page_size", QString::number(kPageSize));
    api_->send("GET", "/api/admin/custodies?" + query.toString(QUrl::FullyEncoded), {}, true,
               [this, seq](const ApiResult &result) {
        if (seq != custodySeq_)
            return;
        loadingCustodies_ = false;
        emit custodyChanged();
        if (result.aborted)
            return;
        if (!result.ok()) {
            setMessage(result.message, true);
            return;
        }
        const auto data = result.data.toObject();
        custodyItems_ = data.value("items").toArray().toVariantList();
        custodyCounts_ = data.value("counts").toObject().toVariantMap();
        custodyTotal_ = data.value("total").toInt(0);
        custodyPage_ = data.value("page").toInt(1);
        emit custodyChanged();
        if (custodyItems_.isEmpty() && custodyPage_ > 1 && custodyTotal_ > 0)
            loadCustodies((custodyTotal_ + kPageSize - 1) / kPageSize, custodyFilter_);
    });
}

void ApprovalViewModel::loadViolations(int page, const QString &userNo, const QString &status,
                                       const QString &type, const QString &from, const QString &to) {
    const quint64 seq = ++violationsSeq_;
    loadingViolations_ = true;
    violationUserNo_ = userNo.trimmed();
    violationStatus_ = status.trimmed();
    violationType_ = type.trimmed();
    violationFrom_ = from.trimmed();
    violationTo_ = to.trimmed();
    emit violationsChanged();

    QUrlQuery query;
    query.addQueryItem("page", QString::number(page > 0 ? page : 1));
    query.addQueryItem("page_size", QString::number(kPageSize));
    if (!violationUserNo_.isEmpty())
        query.addQueryItem("user_no", violationUserNo_);
    if (!violationStatus_.isEmpty())
        query.addQueryItem("status", violationStatus_);
    if (!violationType_.isEmpty())
        query.addQueryItem("type", violationType_);
    if (!violationFrom_.isEmpty())
        query.addQueryItem("from", violationFrom_);
    if (!violationTo_.isEmpty())
        query.addQueryItem("to", violationTo_);
    api_->send("GET", "/api/admin/violations?" + query.toString(QUrl::FullyEncoded), {}, true,
               [this, seq](const ApiResult &result) {
        if (seq != violationsSeq_)
            return;
        loadingViolations_ = false;
        emit violationsChanged();
        if (result.aborted)
            return;
        if (!result.ok()) {
            setMessage(result.message, true);
            return;
        }
        const auto data = result.data.toObject();
        violations_ = data.value("items").toArray().toVariantList();
        violationTotal_ = data.value("total").toInt(0);
        violationPage_ = data.value("page").toInt(1);
        emit violationsChanged();
        if (violations_.isEmpty() && violationPage_ > 1 && violationTotal_ > 0)
            loadViolations((violationTotal_ + kPageSize - 1) / kPageSize, violationUserNo_,
                           violationStatus_, violationType_, violationFrom_, violationTo_);
    });
}

void ApprovalViewModel::refresh() {
    loadPending(pendingPage_);
    loadCustodies(custodyPage_, custodyFilter_);
    loadViolations(violationPage_, violationUserNo_, violationStatus_, violationType_,
                   violationFrom_, violationTo_);
}

void ApprovalViewModel::decide(int reservationId, const QString &decision, const QString &comment) {
    if (reservationId <= 0 || decidingIds_.contains(reservationId))
        return;
    track(decidingIds_, reservationId, true);

    QJsonObject body{{QStringLiteral("decision"), decision}};
    const QString trimmed = comment.trimmed();
    if (!trimmed.isEmpty())
        body.insert(QStringLiteral("comment"), trimmed.left(200));

    api_->send("PUT", QStringLiteral("/api/admin/reservations/%1/approve").arg(reservationId), body, true,
               [this, reservationId, decision](const ApiResult &result) {
        track(decidingIds_, reservationId, false);
        if (result.aborted)
            return;
        if (!result.ok()) {
            setMessage(result.message, true);
            if (result.code == 409) {
                // 状态已变化/窗口已过/设备或申请人状态阻断：刷新呈现最新事实。
                emit pendingChanged();
                refresh();
            }
            return;
        }
        const bool replayed = result.data.toObject().value("replayed").toBool();
        setMessage(decision == QStringLiteral("approve")
                       ? (replayed ? QStringLiteral("该预约此前已批准，已为您刷新列表。")
                                   : QStringLiteral("已批准该预约，申请人将收到通知。"))
                       : (replayed ? QStringLiteral("该预约此前已驳回，已为您刷新列表。")
                                   : QStringLiteral("已驳回该预约，占用时段已释放。")));
        emit pendingChanged();
        refresh();
    });
}

void ApprovalViewModel::confirmReturn(int reservationId, const QString &receivedAt, const QString &conditionNote) {
    if (reservationId <= 0 || confirmingIds_.contains(reservationId))
        return;
    track(confirmingIds_, reservationId, true);

    QJsonObject body{{QStringLiteral("condition_note"), conditionNote.trimmed().left(100)}};
    const QString received = receivedAt.trimmed();
    if (!received.isEmpty())
        body.insert(QStringLiteral("received_at"), received);

    api_->send("PUT", QStringLiteral("/api/admin/reservations/%1/confirm-return").arg(reservationId), body, true,
               [this, reservationId](const ApiResult &result) {
        track(confirmingIds_, reservationId, false);
        if (result.aborted)
            return;
        if (!result.ok()) {
            setMessage(result.message, true);
            if (result.code == 409) {
                // 无持有记录（已被他人确认/释放）：刷新呈现最新事实。
                emit custodyChanged();
                refresh();
            }
            return;
        }
        setMessage(result.data.toObject().value("replayed").toBool()
                       ? QStringLiteral("该设备此前已确认归还，已为您刷新列表。")
                       : QStringLiteral("实物归还已确认，设备恢复接收新预约。"));
        emit custodyChanged();
        refresh();
    });
}

void ApprovalViewModel::relieve(int violationId, const QString &reason) {
    if (violationId <= 0 || relievingIds_.contains(violationId))
        return;
    track(relievingIds_, violationId, true);

    QJsonObject body{{QStringLiteral("reason"), reason.trimmed().left(200)}};
    api_->send("PUT", QStringLiteral("/api/admin/violations/%1/relieve").arg(violationId), body, true,
               [this, violationId](const ApiResult &result) {
        track(relievingIds_, violationId, false);
        if (result.aborted)
            return;
        if (!result.ok()) {
            setMessage(result.message, true);
            if (result.code == 409) {
                // 记录状态已变化（如已被并发解除）：刷新呈现最新事实。
                emit violationsChanged();
                refresh();
            }
            return;
        }
        setMessage(result.data.toObject().value("replayed").toBool()
                       ? QStringLiteral("该违约此前已解除，已为您刷新列表。")
                       : QStringLiteral("违约已解除，用户冻结状态已同步更新。"));
        emit violationsChanged();
        refresh();
    });
}
