// Проверка разбора SSE: sse_test <порт> — шлёт запрос на http://127.0.0.1:<порт>
#include <QCoreApplication>
#include <QJsonObject>
#include <QTimer>
#include <cstdio>

#include "../src/ApiClient.h"

int main(int argc, char **argv) {
    QCoreApplication app(argc, argv);
    ApiClient api;
    QString text;
    int in = 0, out = 0, rc = 2;
    QObject::connect(&api, &ApiClient::textDelta, [&](const QString &t) { text += t; });
    QObject::connect(&api, &ApiClient::usage, [&](int i, int o) { in = i; out = o; });
    QObject::connect(&api, &ApiClient::finished, [&] {
        std::printf("OK text='%s' in=%d out=%d\n", qPrintable(text), in, out);
        rc = (text == "Привет, мир!" && in == 12 && out == 7) ? 0 : 1;
        app.quit();
    });
    QObject::connect(&api, &ApiClient::failed, [&](const QString &m) {
        std::printf("FAILED %s\n", qPrintable(m));
        rc = 3;
        app.quit();
    });
    ApiConfig c;
    c.baseUrl = QString("http://127.0.0.1:%1").arg(argc > 1 ? argv[1] : "8099");
    c.apiKey = argc > 2 ? argv[2] : "test";
    QJsonArray msgs{QJsonObject{{"role", "user"}, {"content", "hi"}}};
    api.send(c, msgs);
    QTimer::singleShot(10000, [&] { std::printf("TIMEOUT\n"); app.quit(); });
    app.exec();
    return rc;
}
