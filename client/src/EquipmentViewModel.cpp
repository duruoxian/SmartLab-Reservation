#include "EquipmentViewModel.h"

#include <QUrlQuery>

EquipmentViewModel::EquipmentViewModel(ApiClient *api, QObject *parent) : QObject(parent), api_(api) {}

void EquipmentViewModel::setMessage(const QString &message, bool error) {
    message_ = message;
    error_ = error;
    emit messageChanged();
}

void EquipmentViewModel::clearMessage() {
    setMessage({});
}

void EquipmentViewModel::reset() {
    ++labsSeq_;
    ++listSeq_;
    ++detailSeq_;
    ++slotsSeq_;
    labs_.clear();
    categories_.clear();
    equipments_.clear();
    total_ = 0;
    page_ = 1;
    pageSize_ = 10;
    detail_.clear();
    slotsData_.clear();
    slotDays_.clear();
    slotsEquipmentId_ = 0;
    loadingLabs_ = false;
    loadingList_ = false;
    loadingDetail_ = false;
    loadingSlots_ = false;
    emit labsChanged();
    emit equipmentsChanged();
    emit detailChanged();
    emit slotsChanged();
    emit loadingChanged();
    clearMessage();
}

void EquipmentViewModel::loadLabs() {
    const quint64 seq = ++labsSeq_;
    loadingLabs_ = true;
    emit loadingChanged();
    api_->send("GET", "/api/labs", {}, true, [this, seq](const ApiResult &result) {
        if (seq != labsSeq_)
            return;
        loadingLabs_ = false;
        emit loadingChanged();
        if (result.aborted)
            return;
        if (!result.ok()) {
            setMessage(result.message, true);
            return;
        }
        const auto data = result.data.toObject();
        labs_ = data.value("items").toArray().toVariantList();
        categories_ = data.value("categories").toArray().toVariantList();
        emit labsChanged();
    });
}

void EquipmentViewModel::loadEquipments(int labId, const QString &category,
                                        const QString &keyword, int page, int pageSize) {
    const quint64 seq = ++listSeq_;
    loadingList_ = true;
    emit loadingChanged();
    clearMessage();

    QUrlQuery query;
    if (labId > 0)
        query.addQueryItem("lab_id", QString::number(labId));
    const QString trimmedCategory = category.trimmed();
    if (!trimmedCategory.isEmpty())
        query.addQueryItem("category", trimmedCategory);
    const QString trimmedKeyword = keyword.trimmed();
    if (!trimmedKeyword.isEmpty())
        query.addQueryItem("keyword", trimmedKeyword.left(30));
    query.addQueryItem("page", QString::number(page > 0 ? page : 1));
    query.addQueryItem("page_size", QString::number(pageSize == 20 ? 20 : 10));

    api_->send("GET", "/api/equipments?" + query.toString(QUrl::FullyEncoded), {}, true,
               [this, seq](const ApiResult &result) {
        if (seq != listSeq_)
            return;
        loadingList_ = false;
        emit loadingChanged();
        if (result.aborted)
            return;
        if (!result.ok()) {
            setMessage(result.message, true);
            return;
        }
        const auto data = result.data.toObject();
        equipments_ = data.value("items").toArray().toVariantList();
        total_ = data.value("total").toInt(0);
        page_ = data.value("page").toInt(1);
        pageSize_ = data.value("page_size").toInt(10);
        emit equipmentsChanged();
    });
}

void EquipmentViewModel::loadEquipmentDetail(int equipmentId) {
    if (equipmentId <= 0)
        return;
    const quint64 seq = ++detailSeq_;
    if (detail_.value("id").toInt() != equipmentId) {
        detail_.clear();
        emit detailChanged();
    }
    loadingDetail_ = true;
    emit loadingChanged();
    clearMessage();

    api_->send("GET", QStringLiteral("/api/equipments/%1").arg(equipmentId), {}, true,
               [this, seq](const ApiResult &result) {
        if (seq != detailSeq_)
            return;
        loadingDetail_ = false;
        emit loadingChanged();
        if (result.aborted)
            return;
        if (!result.ok()) {
            detail_.clear();
            emit detailChanged();
            setMessage(result.message, true);
            return;
        }
        detail_ = result.data.toObject().toVariantMap();
        emit detailChanged();
    });
}

void EquipmentViewModel::loadEquipmentSlots(int equipmentId, const QString &fromDate, int days) {
    if (equipmentId <= 0)
        return;
    const quint64 seq = ++slotsSeq_;
    if (slotsEquipmentId_ != equipmentId) {
        slotsEquipmentId_ = equipmentId;
        emit slotsChanged();
    }
    if (detail_.value("id").toInt() != equipmentId) {
        slotsData_.clear();
        slotDays_.clear();
        emit slotsChanged();
    }
    loadingSlots_ = true;
    emit loadingChanged();

    QUrlQuery query;
    if (!fromDate.trimmed().isEmpty())
        query.addQueryItem("from_date", fromDate.trimmed());
    query.addQueryItem("days", QString::number(qBound(1, days, 14)));

    api_->send("GET", QStringLiteral("/api/equipments/%1/slots?").arg(equipmentId) + query.toString(QUrl::FullyEncoded),
               {}, true, [this, seq](const ApiResult &result) {
        if (seq != slotsSeq_)
            return;
        loadingSlots_ = false;
        emit loadingChanged();
        if (result.aborted)
            return;
        if (!result.ok()) {
            slotsData_.clear();
            slotDays_.clear();
            emit slotsChanged();
            setMessage(result.message, true);
            return;
        }
        slotsData_ = result.data.toObject().toVariantMap();
        slotDays_ = slotsData_.value("days").toList();
        emit slotsChanged();
    });
}
