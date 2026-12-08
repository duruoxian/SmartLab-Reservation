#include "UserViewModel.h"

#include <QRegularExpression>
#include <QUrlQuery>
#include <utility>

namespace {
bool validAccount(const QString &value) {
    static const QRegularExpression pattern(QStringLiteral("^[A-Za-z0-9]{8,12}$"));
    return pattern.match(value.trimmed()).hasMatch();
}

bool validPhone(const QString &value) {
    static const QRegularExpression pattern(QStringLiteral("^1[3-9][0-9]{9}$"));
    return pattern.match(value.trimmed()).hasMatch();
}
}  // namespace

UserViewModel::UserViewModel(ApiClient *api, QObject *parent) : QObject(parent), api_(api) {
    connect(api_, &ApiClient::sessionExpired, this, [this](const QString &reason) {
        clearSession();
        setMessage(reason.isEmpty() ? QStringLiteral("登录状态已失效，请重新登录。") : reason, true);
    });
}

void UserViewModel::setMessage(const QString &message, bool error) {
    message_ = message;
    error_ = error;
    emit messageChanged();
}

void UserViewModel::clearMessage() {
    setMessage({});
}

void UserViewModel::setUser(const QJsonValue &data) {
    user_ = data.toObject().toVariantMap();
    emit userChanged();
}

void UserViewModel::clearSession() {
    api_->clearSessionAndAbort();
    activeSubmissions_.clear();
    loadingProfile_ = false;
    loadingAccounts_ = false;
    ++profileSeq_;
    ++accountsSeq_;
    accounts_.clear();
    page_ = 1;
    hasMore_ = false;
    emit busyChanged();
    emit accountsChanged();
    setUser({});
}

void UserViewModel::handleError(const ApiResult &result) {
    if (result.aborted)
        return;
    const auto retry = result.data.toObject().value("retry_after").toInt();
    setMessage(retry > 0 ? result.message + QStringLiteral("，约 %1 分钟后可重试。").arg((retry + 59) / 60)
                         : result.message, true);
}

void UserViewModel::submitRequest(const QString &opKey, const QByteArray &method, const QString &path,
                                  const QJsonObject &body, bool authenticated, ApiClient::Callback callback) {
    if (activeSubmissions_.contains(opKey))
        return;
    activeSubmissions_.insert(opKey);
    emit busyChanged();
    clearMessage();
    api_->send(method, path, body, authenticated,
               [this, opKey, callback = std::move(callback)](const ApiResult &result) {
        activeSubmissions_.remove(opKey);
        emit busyChanged();
        if (result.aborted)
            return;
        if (!result.ok()) {
            handleError(result);
            return;
        }
        callback(result);
    });
}

bool UserViewModel::passwordConfirmed(const QString &password, const QString &confirmation) {
    if (password != confirmation) {
        setMessage(QStringLiteral("两次输入的密码不一致。"), true);
        return false;
    }
    static const QRegularExpression pattern(QStringLiteral("^(?=.*[A-Za-z])(?=.*[0-9]).{8,32}$"));
    if (!pattern.match(password).hasMatch()) {
        setMessage(QStringLiteral("请设置 8 至 32 位密码，包含英文字母和数字。"), true);
        return false;
    }
    return true;
}

void UserViewModel::loadRoles() {
    const quint64 seq = ++rolesSeq_;
    loadingRoles_ = true;
    api_->send("GET", "/api/auth/roles", {}, false, [this, seq](const ApiResult &result) {
        if (seq != rolesSeq_)
            return;
        loadingRoles_ = false;
        if (!result.ok()) {
            handleError(result);
            return;
        }
        roles_ = result.data.toArray().toVariantList();
        emit rolesChanged();
    });
}

void UserViewModel::login(const QString &userNo, const QString &password) {
    if (!validAccount(userNo) || password.isEmpty()) {
        setMessage(QStringLiteral("请输入 8 至 12 位学号或工号及密码。"), true);
        return;
    }
    submitRequest(QStringLiteral("login"), "POST", "/api/auth/login", {{"user_no", userNo}, {"password", password}}, false,
                  [this](const ApiResult &result) {
        const auto data = result.data.toObject();
        api_->setToken(data.value("token").toString());
        setUser(data.value("user"));
    });
}

void UserViewModel::registerAccount(const QVariantMap &form, const QString &confirmation) {
    if (!validAccount(form.value("user_no").toString()) || !validPhone(form.value("phone").toString())
        || form.value("name").toString().trimmed().isEmpty() || form.value("college").toString().trimmed().isEmpty()
        || form.value("major").toString().trimmed().isEmpty()) {
        setMessage(QStringLiteral("请填写有效的账号、姓名、学院、专业和手机号。"), true);
        return;
    }
    if (!passwordConfirmed(form.value("password").toString(), confirmation))
        return;
    submitRequest(QStringLiteral("register"), "POST", "/api/auth/register", QJsonObject::fromVariantMap(form), false, [this](const ApiResult &result) {
        const auto data = result.data.toObject();
        emit registered(data.value("user").toObject().value("user_no").toString());
        setMessage(QStringLiteral("注册成功，请使用新账号登录。"));
        emit recoveryCodeReady(data.value("recovery_code").toString());
    });
}

void UserViewModel::resetPassword(const QVariantMap &form, const QString &confirmation) {
    if (!validAccount(form.value("user_no").toString()) || !validPhone(form.value("phone").toString())
        || form.value("recovery_code").toString().trimmed().length() != 24) {
        setMessage(QStringLiteral("请检查账号、预留手机号和 24 位恢复码。"), true);
        return;
    }
    if (!passwordConfirmed(form.value("new_password").toString(), confirmation))
        return;
    submitRequest(QStringLiteral("reset_password"), "POST", "/api/auth/reset-password", QJsonObject::fromVariantMap(form), false,
                  [this, userNo = form.value("user_no").toString()](const ApiResult &result) {
        emit passwordReset(userNo);
        setMessage(result.message);
    });
}

void UserViewModel::refreshProfile() {
    const quint64 seq = ++profileSeq_;
    loadingProfile_ = true;
    emit busyChanged();
    api_->send("GET", "/api/users/me", {}, true, [this, seq](const ApiResult &result) {
        if (seq != profileSeq_)
            return;
        loadingProfile_ = false;
        emit busyChanged();
        if (!result.ok()) {
            handleError(result);
            return;
        }
        setUser(result.data);
    });
}

void UserViewModel::updateProfile(const QVariantMap &form) {
    if (!validPhone(form.value("phone").toString()) || form.value("college").toString().trimmed().isEmpty()
        || form.value("major").toString().trimmed().isEmpty()) {
        setMessage(QStringLiteral("请填写学院、专业和有效的预留手机号。"), true);
        return;
    }
    submitRequest(QStringLiteral("update_profile"), "PUT", "/api/users/me", QJsonObject::fromVariantMap(form), true, [this](const ApiResult &result) {
        setUser(result.data);
        setMessage(result.message);
    });
}

void UserViewModel::changePassword(const QString &current, const QString &password, const QString &confirmation) {
    if (!passwordConfirmed(password, confirmation))
        return;
    submitRequest(QStringLiteral("change_password"), "PUT", "/api/users/me/password", {{"current_password", current}, {"new_password", password}}, true,
                  [this](const ApiResult &result) {
        clearSession();
        setMessage(result.message);
    });
}

void UserViewModel::renewRecoveryCode(const QString &current) {
    submitRequest(QStringLiteral("renew_recovery_code"), "POST", "/api/users/me/recovery-code", {{"current_password", current}}, true,
                  [this](const ApiResult &result) {
        emit recoveryCodeReady(result.data.toObject().value("recovery_code").toString());
    });
}

void UserViewModel::logout() {
    const QString oldToken = api_->token();
    clearSession();
    clearMessage();
    api_->sendLogout(oldToken);
}

void UserViewModel::loadAccounts(const QString &keyword, int page) {
    const quint64 seq = ++accountsSeq_;
    loadingAccounts_ = true;
    emit busyChanged();
    QUrlQuery query;
    query.addQueryItem("keyword", keyword.trimmed());
    query.addQueryItem("page", QString::number(page));
    api_->send("GET", "/api/admin/users?" + query.toString(QUrl::FullyEncoded), {}, true,
               [this, seq](const ApiResult &result) {
        if (seq != accountsSeq_)
            return;
        loadingAccounts_ = false;
        emit busyChanged();
        if (!result.ok()) {
            handleError(result);
            return;
        }
        const auto data = result.data.toObject();
        accounts_ = data.value("items").toArray().toVariantList();
        page_ = data.value("page").toInt(1);
        hasMore_ = data.value("has_more").toBool();
        emit accountsChanged();
    });
}

void UserViewModel::changeRole(int id, const QString &role) {
    submitRequest(QStringLiteral("change_role:%1").arg(id), "PUT", QStringLiteral("/api/admin/users/%1/role").arg(id), {{"role", role}}, true,
                  [this, id](const ApiResult &result) {
        for (auto &item : accounts_) {
            if (item.toMap().value("id").toInt() == id) {
                item = result.data.toObject().toVariantMap();
                break;
            }
        }
        emit accountsChanged();
        setMessage(result.message);
    });
}
