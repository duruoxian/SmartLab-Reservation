#include "ReservationViewModel.h"

#include <QDateTime>
#include <QLatin1Char>
#include <QUuid>
#include <QUrlQuery>

namespace {
constexpr int kMaxPurposeLength = 200;
constexpr int kMaxNoteLength = 100;
constexpr int kPageSize = 10;

QString slotKey(const QString &date, const QString &start, const QString &end, const QString &purpose) {
    return QStringList{date, start, end, purpose}.join(QLatin1Char('|'));
}
}  // namespace

ReservationViewModel::ReservationViewModel(ApiClient *api, QObject *parent) : QObject(parent), api_(api) {}

void ReservationViewModel::setMessage(const QString &message, bool error) {
    message_ = message;
    error_ = error;
    emit messageChanged();
}

void ReservationViewModel::clearMessage() {
    setMessage({});
}

void ReservationViewModel::clearPendingKey() {
    pendingKey_.clear();
    pendingFingerprint_.clear();
}

void ReservationViewModel::reset() {
    ++listSeq_;
    clearPendingKey();
    draft_.clear();
    reservations_.clear();
    statusCounts_.clear();
    total_ = 0;
    page_ = 1;
    pageSize_ = kPageSize;
    actingIds_.clear();
    submitting_ = false;
    loadingList_ = false;
    emit draftChanged();
    emit submittingChanged();
    emit loadingListChanged();
    emit reservationsChanged();
    clearMessage();
}

void ReservationViewModel::prepareDraft(int equipmentId, const QString &equipmentCode,
                                        const QString &equipmentName, const QString &labName,
                                        const QString &date, const QString &startTime, const QString &endTime) {
    if (equipmentId <= 0)
        return;
    draft_ = QVariantMap{
        {QStringLiteral("equipment_id"), equipmentId},
        {QStringLiteral("equipment_code"), equipmentCode},
        {QStringLiteral("equipment_name"), equipmentName},
        {QStringLiteral("lab_name"), labName},
        {QStringLiteral("date"), date},
        {QStringLiteral("start_time"), startTime},
        {QStringLiteral("end_time"), endTime},
    };
    clearPendingKey();
    clearMessage();
    emit draftChanged();
}

void ReservationViewModel::clearDraft() {
    if (draft_.isEmpty())
        return;
    draft_.clear();
    clearPendingKey();
    emit draftChanged();
}

QString ReservationViewModel::frozenSuffix(const ApiResult &result) const {
    const qint64 frozenUntil = result.data.toObject().value("frozen_until").toVariant().toLongLong();
    if (frozenUntil <= 0)
        return {};
    return QStringLiteral("（解冻时间：%1）").arg(
        QDateTime::fromSecsSinceEpoch(frozenUntil).toString(QStringLiteral("yyyy-MM-dd HH:mm")));
}

void ReservationViewModel::submitReservation(const QString &purpose) {
    if (submitting_ || draft_.isEmpty())
        return;
    const QString trimmed = purpose.trimmed();
    if (trimmed.isEmpty()) {
        setMessage(QStringLiteral("请填写预约用途。"), true);
        return;
    }

    const QString date = draft_.value("date").toString();
    const QString startTime = draft_.value("start_time").toString();
    const QString endTime = draft_.value("end_time").toString();
    const QString fingerprint = slotKey(date, startTime, endTime, trimmed);
    if (pendingKey_.isEmpty() || fingerprint != pendingFingerprint_) {
        pendingKey_ = QUuid::createUuid().toString(QUuid::WithoutBraces);
        pendingFingerprint_ = fingerprint;
    }

    QJsonObject body{
        {QStringLiteral("equipment_id"), draft_.value("equipment_id").toInt()},
        {QStringLiteral("date"), date},
        {QStringLiteral("start_time"), startTime},
        {QStringLiteral("end_time"), endTime},
        {QStringLiteral("purpose"), trimmed.left(kMaxPurposeLength)},
        {QStringLiteral("request_key"), pendingKey_},
    };

    submitting_ = true;
    emit submittingChanged();
    clearMessage();
    api_->send("POST", "/api/reservations", body, true, [this](const ApiResult &result) {
        submitting_ = false;
        emit submittingChanged();
        if (result.aborted) {
            clearPendingKey();
            return;
        }
        if (result.code == 0) {
            // 网络超时：保留 request_key，下次重试复用同一幂等键。
            setMessage(result.message, true);
            return;
        }
        clearPendingKey();
        if (!result.ok()) {
            if (result.code == 403
                && result.data.toObject().value("reason").toString() == QStringLiteral("account_frozen")) {
                setMessage(result.message + frozenSuffix(result), true);
                return;
            }
            setMessage(result.message, true);
            const QString reason = result.data.toObject().value("reason").toString();
            if (result.code == 409 && !reason.isEmpty())
                emit conflictOccurred(reason);
            return;
        }
        const auto reservation = result.data.toObject().value("reservation").toObject().toVariantMap();
        draft_.clear();
        emit draftChanged();
        setMessage(result.data.toObject().value("replayed").toBool()
                       ? QStringLiteral("该预约此前已提交成功，已为您定位原申请。")
                       : QStringLiteral("预约申请已提交，请等待管理员审批。"));
        emit submitted(reservation);
    });
}

void ReservationViewModel::loadMyReservations(int page, const QString &status) {
    const quint64 seq = ++listSeq_;
    loadingList_ = true;
    emit loadingListChanged();

    lastStatus_ = status.trimmed();
    QUrlQuery query;
    query.addQueryItem("page", QString::number(page > 0 ? page : 1));
    query.addQueryItem("page_size", QString::number(kPageSize));
    if (!lastStatus_.isEmpty())
        query.addQueryItem("status", lastStatus_);
    api_->send("GET", "/api/reservations/my?" + query.toString(QUrl::FullyEncoded), {}, true,
               [this, seq](const ApiResult &result) {
        if (seq != listSeq_)
            return;
        loadingList_ = false;
        emit loadingListChanged();
        if (result.aborted)
            return;
        if (!result.ok()) {
            setMessage(result.message, true);
            return;
        }
        const auto data = result.data.toObject();
        reservations_ = data.value("items").toArray().toVariantList();
        total_ = data.value("total").toInt(0);
        page_ = data.value("page").toInt(1);
        pageSize_ = data.value("page_size").toInt(kPageSize);
        statusCounts_ = data.value("status_counts").toObject().toVariantMap();
        emit reservationsChanged();
        // 取消或筛选后当前页可能已越界（空页但有总数）：回退到上一页。
        if (reservations_.isEmpty() && page_ > 1 && total_ > 0)
            loadMyReservations(page_ - 1, lastStatus_);
    });
}

void ReservationViewModel::cancelReservation(int reservationId, const QString &reason) {
    if (reservationId <= 0 || actingIds_.contains(reservationId))
        return;
    actingIds_.insert(reservationId);
    emit reservationsChanged();

    QJsonObject body;
    const QString trimmed = reason.trimmed();
    if (!trimmed.isEmpty())
        body.insert(QStringLiteral("reason"), trimmed.left(kMaxPurposeLength));

    api_->send("PUT", QStringLiteral("/api/reservations/%1/cancel").arg(reservationId), body, true,
               [this, reservationId](const ApiResult &result) {
        actingIds_.remove(reservationId);
        emit reservationsChanged();
        if (result.aborted)
            return;
        if (result.code == 0) {
            // 取消幂等（已取消再取消返回 replayed），超时后可安全重试。
            setMessage(result.message, true);
            return;
        }
        if (!result.ok()) {
            setMessage(result.message, true);
            return;
        }
        setMessage(QStringLiteral("预约已取消，占用的时段已释放。"));
        emit cancelled(reservationId);
        loadMyReservations(page_, lastStatus_);
    });
}

void ReservationViewModel::finishUsage(int reservationId, const ApiResult &result,
                                       const QString &successMessage) {
    actingIds_.remove(reservationId);
    emit reservationsChanged();
    if (result.aborted)
        return;
    if (result.code == 0) {
        // 签到/归还各自幂等（replayed），网络超时后可安全重试。
        setMessage(result.message, true);
        return;
    }
    if (!result.ok()) {
        setMessage(result.message, true);
        const QString reason = result.data.toObject().value("reason").toString();
        // 服务端已完成超时结算（扫描器未跟上）：提示后自动刷新列表呈现最新状态。
        if (result.code == 409 && (reason == QStringLiteral("checkin_window_closed")
                                   || reason == QStringLiteral("return_deadline_passed"))) {
            emit conflictOccurred(reason);
            loadMyReservations(page_, lastStatus_);
        }
        return;
    }
    setMessage(result.data.toObject().value("replayed").toBool()
                   ? QStringLiteral("该操作此前已生效，已为您刷新记录。")
                   : successMessage);
}

void ReservationViewModel::checkIn(int reservationId) {
    if (reservationId <= 0 || actingIds_.contains(reservationId))
        return;
    actingIds_.insert(reservationId);
    emit reservationsChanged();

    api_->send("PUT", QStringLiteral("/api/reservations/%1/checkin").arg(reservationId), {}, true,
               [this, reservationId](const ApiResult &result) {
        finishUsage(reservationId, result, QStringLiteral("签到成功，设备已交接，请注意按时归还。"));
        if (result.ok()) {
            emit checkedIn(reservationId);
            loadMyReservations(page_, lastStatus_);
        }
    });
}

void ReservationViewModel::returnReservation(int reservationId, const QString &conditionNote) {
    if (reservationId <= 0 || actingIds_.contains(reservationId))
        return;
    const QString trimmed = conditionNote.trimmed();
    if (trimmed.isEmpty()) {
        setMessage(QStringLiteral("请填写设备状况说明。"), true);
        return;
    }
    actingIds_.insert(reservationId);
    emit reservationsChanged();

    QJsonObject body{{QStringLiteral("condition_note"), trimmed.left(kMaxNoteLength)}};
    api_->send("PUT", QStringLiteral("/api/reservations/%1/return").arg(reservationId), body, true,
               [this, reservationId](const ApiResult &result) {
        finishUsage(reservationId, result, QStringLiteral("归还成功，感谢规范使用实验室设备。"));
        if (result.ok()) {
            emit returned(reservationId);
            loadMyReservations(page_, lastStatus_);
        }
    });
}
