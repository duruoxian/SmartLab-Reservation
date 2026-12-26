#include "ApiClient.h"
#include "ApprovalViewModel.h"
#include "EquipmentViewModel.h"
#include "NotificationViewModel.h"
#include "ReservationViewModel.h"
#include "UserViewModel.h"
#include "WorkspaceApi.h"
#include <QApplication>

#include <QCommandLineOption>
#include <QCommandLineParser>
#include <QGuiApplication>
#include <QHostAddress>
#include <QIcon>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include <QQuickStyle>

namespace {
bool isLoopbackHost(const QString &host) {
    const QString lower = host.trimmed().toLower();
    if (lower == QStringLiteral("localhost"))
        return true;
    QHostAddress addr;
    return addr.setAddress(lower) && addr.isLoopback();
}
}  // namespace

int main(int argc, char **argv) {
    QApplication app(argc, argv);
    app.setWindowIcon(QIcon(QStringLiteral(":/smartlab/assets/smartlab.png")));
    app.setApplicationName(QStringLiteral("SmartLab"));
    app.setApplicationDisplayName(QStringLiteral("智约实验室设备预约系统"));
    app.setApplicationVersion(QStringLiteral("0.1.0"));
    QQuickStyle::setStyle(QStringLiteral("Material"));

    QCommandLineParser parser;
    parser.addHelpOption();
    parser.addVersionOption();
    QCommandLineOption apiUrl("api-url", QStringLiteral("API 服务地址"), "url", "http://127.0.0.1:8765");
    QCommandLineOption allowInsecure("allow-insecure", QStringLiteral("允许对非本机回环地址使用明文 HTTP"));
    parser.addOption(apiUrl);
    parser.addOption(allowInsecure);
    parser.process(app);

    const QUrl address(parser.value(apiUrl));
    if (!address.isValid() || address.host().isEmpty() || !address.userInfo().isEmpty() ||
            (address.scheme() != "https" && address.scheme() != "http")) {
        qCritical("Invalid --api-url.");
        return 2;
    }
    if (address.scheme() == "http" && !isLoopbackHost(address.host()) && !parser.isSet(allowInsecure)) {
        qCritical("Refusing insecure HTTP for non-loopback host '%s'. Use https:// or pass --allow-insecure.",
                  qUtf8Printable(address.host()));
        return 2;
    }

    ApiClient apiClient(address);
    WorkspaceApi workspaceApi(&apiClient);
    UserViewModel userViewModel(&apiClient);
    EquipmentViewModel equipmentViewModel(&apiClient);
    ReservationViewModel reservationViewModel(&apiClient);
    ApprovalViewModel approvalViewModel(&apiClient);
    NotificationViewModel notificationViewModel(&apiClient);
    QObject::connect(&userViewModel, &UserViewModel::userChanged, &equipmentViewModel, [&]() {
        if (!userViewModel.loggedIn())
            equipmentViewModel.reset();
    });
    QObject::connect(&userViewModel, &UserViewModel::userChanged, &reservationViewModel, [&]() {
        if (!userViewModel.loggedIn())
            reservationViewModel.reset();
    });
    QObject::connect(&userViewModel, &UserViewModel::userChanged, &approvalViewModel, [&]() {
        if (!userViewModel.loggedIn())
            approvalViewModel.reset();
    });
    QObject::connect(&userViewModel, &UserViewModel::userChanged, &notificationViewModel, [&]() {
        if (userViewModel.loggedIn())
            notificationViewModel.start();
        else
            notificationViewModel.reset();
    });

    QQmlApplicationEngine engine;
    engine.rootContext()->setContextProperty("workspaceApi", &workspaceApi);
    engine.rootContext()->setContextProperty("viewModel", &userViewModel);
    engine.rootContext()->setContextProperty("equipmentViewModel", &equipmentViewModel);
    engine.rootContext()->setContextProperty("reservationViewModel", &reservationViewModel);
    engine.rootContext()->setContextProperty("approvalViewModel", &approvalViewModel);
    engine.rootContext()->setContextProperty("notificationViewModel", &notificationViewModel);
    engine.load(QUrl(QStringLiteral("qrc:/qt/qml/SmartLab/ui/qml/Main.qml")));
    if (engine.rootObjects().isEmpty())
        return 1;
    return app.exec();
}
