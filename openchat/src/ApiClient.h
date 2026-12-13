#pragma once
#include <QJsonArray>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QObject>
#include <QString>

struct ApiConfig {
    QString baseUrl = "https://api.anthropic.com";
    QString authScheme = "x-api-key";   // или "Bearer" (для шлюзов)
    QString apiKey;
    QString model = "claude-sonnet-5-5";
    QString system;
    QString extraHeader;                // "Имя: значение", например для шлюза
    int maxTokens = 4096;
    double priceIn = 0.0;               // $ за 1 млн токенов (задаёт пользователь)
    double priceOut = 0.0;
};

ApiConfig loadConfig();
void saveConfig(const ApiConfig &c);

// Клиент Messages API со стримингом (SSE).
class ApiClient : public QObject {
    Q_OBJECT
public:
    explicit ApiClient(QObject *parent = nullptr);
    void send(const ApiConfig &cfg, const QJsonArray &messages);
    void abort();
    bool busy() const { return m_reply != nullptr; }

signals:
    void textDelta(const QString &text);
    void usage(int inTokens, int outTokens);
    void finished();
    void failed(const QString &message);

private:
    void onReadyRead();
    void onFinished();
    void processLine(const QByteArray &line);

    QNetworkAccessManager m_nam;
    QNetworkReply *m_reply = nullptr;
    QByteArray m_buf, m_errBody;
    int m_in = 0, m_out = 0;
    bool m_aborted = false, m_failed = false;
};
