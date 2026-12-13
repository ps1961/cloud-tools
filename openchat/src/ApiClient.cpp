#include "ApiClient.h"

#include <QJsonDocument>
#include <QJsonObject>
#include <QNetworkRequest>
#include <QSettings>
#include <QUrl>

ApiConfig loadConfig() {
    QSettings s;
    ApiConfig c;
    c.baseUrl = s.value("baseUrl", c.baseUrl).toString();
    c.authScheme = s.value("authScheme", c.authScheme).toString();
    c.apiKey = s.value("apiKey").toString();
    c.model = s.value("model", c.model).toString();
    c.system = s.value("system").toString();
    c.extraHeader = s.value("extraHeader").toString();
    c.maxTokens = s.value("maxTokens", c.maxTokens).toInt();
    c.priceIn = s.value("priceIn", 0.0).toDouble();
    c.priceOut = s.value("priceOut", 0.0).toDouble();
    return c;
}

void saveConfig(const ApiConfig &c) {
    QSettings s;
    s.setValue("baseUrl", c.baseUrl);
    s.setValue("authScheme", c.authScheme);
    s.setValue("apiKey", c.apiKey);
    s.setValue("model", c.model);
    s.setValue("system", c.system);
    s.setValue("extraHeader", c.extraHeader);
    s.setValue("maxTokens", c.maxTokens);
    s.setValue("priceIn", c.priceIn);
    s.setValue("priceOut", c.priceOut);
}

ApiClient::ApiClient(QObject *parent) : QObject(parent) {}

void ApiClient::send(const ApiConfig &c, const QJsonArray &messages) {
    if (m_reply) return;

    QString base = c.baseUrl.trimmed();
    while (base.endsWith('/')) base.chop(1);
    if (base.endsWith("/v1")) base.chop(3);

    QNetworkRequest req{QUrl(base + "/v1/messages")};
    req.setHeader(QNetworkRequest::ContentTypeHeader, "application/json");
    req.setRawHeader("anthropic-version", "2023-06-01");
    if (c.authScheme == "Bearer")
        req.setRawHeader("Authorization", "Bearer " + c.apiKey.toUtf8());
    else
        req.setRawHeader("x-api-key", c.apiKey.toUtf8());
    const int colon = c.extraHeader.indexOf(':');
    if (colon > 0)
        req.setRawHeader(c.extraHeader.left(colon).trimmed().toUtf8(),
                         c.extraHeader.mid(colon + 1).trimmed().toUtf8());
    req.setTransferTimeout(120000);  // таймаут простоя соединения

    QJsonObject body{{"model", c.model},
                     {"max_tokens", c.maxTokens},
                     {"stream", true},
                     {"messages", messages}};
    if (!c.system.trimmed().isEmpty()) body["system"] = c.system;

    m_buf.clear();
    m_errBody.clear();
    m_in = m_out = 0;
    m_aborted = m_failed = false;

    m_reply = m_nam.post(req, QJsonDocument(body).toJson(QJsonDocument::Compact));
    connect(m_reply, &QNetworkReply::readyRead, this, &ApiClient::onReadyRead);
    connect(m_reply, &QNetworkReply::finished, this, &ApiClient::onFinished);
}

void ApiClient::abort() {
    if (m_reply) {
        m_aborted = true;
        m_reply->abort();
    }
}

void ApiClient::onReadyRead() {
    if (!m_reply) return;
    const int status = m_reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
    const QByteArray chunk = m_reply->readAll();
    if (status >= 400) {  // тело ошибки накапливаем и разбираем в onFinished
        m_errBody += chunk;
        return;
    }
    m_buf += chunk;
    int nl;
    while ((nl = m_buf.indexOf('\n')) >= 0) {
        const QByteArray line = m_buf.left(nl).trimmed();
        m_buf.remove(0, nl + 1);
        processLine(line);
    }
}

void ApiClient::processLine(const QByteArray &line) {
    if (!line.startsWith("data:")) return;  // строки "event:" и пустые не нужны
    const QJsonObject o = QJsonDocument::fromJson(line.mid(5).trimmed()).object();
    const QString type = o["type"].toString();

    if (type == "content_block_delta") {
        const QJsonObject d = o["delta"].toObject();
        if (d["type"].toString() == "text_delta") emit textDelta(d["text"].toString());
    } else if (type == "message_start") {
        const QJsonObject u = o["message"].toObject()["usage"].toObject();
        // Токены кэша тоже входят во вход; для оценки суммируем их.
        m_in = u["input_tokens"].toInt() + u["cache_creation_input_tokens"].toInt() +
               u["cache_read_input_tokens"].toInt();
        m_out = u["output_tokens"].toInt();
        emit usage(m_in, m_out);
    } else if (type == "message_delta") {
        const QJsonObject u = o["usage"].toObject();
        if (u.contains("output_tokens")) m_out = u["output_tokens"].toInt();
        emit usage(m_in, m_out);
    } else if (type == "error") {
        m_failed = true;
        emit failed(o["error"].toObject()["message"].toString("Ошибка потока"));
    }
}

void ApiClient::onFinished() {
    QNetworkReply *r = m_reply;
    m_reply = nullptr;
    const int status = r->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
    const auto err = r->error();

    if (status >= 400) {
        m_errBody += r->readAll();
        QString msg = QJsonDocument::fromJson(m_errBody).object()["error"].toObject()["message"].toString();
        if (msg.isEmpty()) msg = QString::fromUtf8(m_errBody).left(500);
        emit failed(QString("HTTP %1: %2").arg(status).arg(msg));
    } else if (err == QNetworkReply::OperationCanceledError && m_aborted) {
        emit finished();
    } else if (err != QNetworkReply::NoError) {
        emit failed(r->errorString());
    } else if (!m_failed) {
        emit finished();
    }
    r->deleteLater();
}
