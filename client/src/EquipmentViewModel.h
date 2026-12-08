#pragma once

#include "ApiClient.h"
#include <QObject>
#include <QVariantList>
#include <QVariantMap>

class EquipmentViewModel : public QObject {
    Q_OBJECT
    Q_PROPERTY(QVariantList labs READ labs NOTIFY labsChanged)
    Q_PROPERTY(QVariantList categories READ categories NOTIFY labsChanged)
    Q_PROPERTY(QVariantList equipments READ equipments NOTIFY equipmentsChanged)
    Q_PROPERTY(int total READ total NOTIFY equipmentsChanged)
    Q_PROPERTY(int page READ page NOTIFY equipmentsChanged)
    Q_PROPERTY(int pageSize READ pageSize NOTIFY equipmentsChanged)
    Q_PROPERTY(bool hasMore READ hasMore NOTIFY equipmentsChanged)
    Q_PROPERTY(QVariantMap detail READ detail NOTIFY detailChanged)
    Q_PROPERTY(QVariantMap slotsData READ slotsData NOTIFY slotsChanged)
    Q_PROPERTY(QVariantList slotDays READ slotDays NOTIFY slotsChanged)
    Q_PROPERTY(int slotsEquipmentId READ slotsEquipmentId NOTIFY slotsChanged)
    Q_PROPERTY(bool loadingLabs READ loadingLabs NOTIFY loadingChanged)
    Q_PROPERTY(bool loadingList READ loadingList NOTIFY loadingChanged)
    Q_PROPERTY(bool loadingDetail READ loadingDetail NOTIFY loadingChanged)
    Q_PROPERTY(bool loadingSlots READ loadingSlots NOTIFY loadingChanged)
    Q_PROPERTY(QString message READ message NOTIFY messageChanged)
    Q_PROPERTY(bool error READ error NOTIFY messageChanged)

public:
    explicit EquipmentViewModel(ApiClient *api, QObject *parent = nullptr);

    QVariantList labs() const { return labs_; }
    QVariantList categories() const { return categories_; }
    QVariantList equipments() const { return equipments_; }
    int total() const { return total_; }
    int page() const { return page_; }
    int pageSize() const { return pageSize_; }
    bool hasMore() const { return page_ * pageSize_ < total_; }
    QVariantMap detail() const { return detail_; }
    QVariantMap slotsData() const { return slotsData_; }
    QVariantList slotDays() const { return slotDays_; }
    int slotsEquipmentId() const { return slotsEquipmentId_; }
    bool loadingLabs() const { return loadingLabs_; }
    bool loadingList() const { return loadingList_; }
    bool loadingDetail() const { return loadingDetail_; }
    bool loadingSlots() const { return loadingSlots_; }
    QString message() const { return message_; }
    bool error() const { return error_; }

    Q_INVOKABLE void clearMessage();
    Q_INVOKABLE void reset();
    Q_INVOKABLE void loadLabs();
    Q_INVOKABLE void loadEquipments(int labId = 0, const QString &category = {},
                                    const QString &keyword = {}, int page = 1, int pageSize = 10);
    Q_INVOKABLE void loadEquipmentDetail(int equipmentId);
    Q_INVOKABLE void loadEquipmentSlots(int equipmentId, const QString &fromDate = {}, int days = 14);

signals:
    void labsChanged();
    void equipmentsChanged();
    void detailChanged();
    void slotsChanged();
    void loadingChanged();
    void messageChanged();

private:
    void setMessage(const QString &message, bool error = false);

    ApiClient *api_ = nullptr;
    QVariantList labs_;
    QVariantList categories_;
    QVariantList equipments_;
    int total_ = 0;
    int page_ = 1;
    int pageSize_ = 10;
    QVariantMap detail_;
    QVariantMap slotsData_;
    QVariantList slotDays_;
    int slotsEquipmentId_ = 0;
    bool loadingLabs_ = false;
    bool loadingList_ = false;
    bool loadingDetail_ = false;
    bool loadingSlots_ = false;
    QString message_;
    bool error_ = false;
    quint64 labsSeq_ = 0;
    quint64 listSeq_ = 0;
    quint64 detailSeq_ = 0;
    quint64 slotsSeq_ = 0;
};
