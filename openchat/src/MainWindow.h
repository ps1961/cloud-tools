#pragma once
#include <QDateTime>
#include <QJsonArray>
#include <QMainWindow>
#include <QTimer>
#include <QVector>

#include "ApiClient.h"

class QLabel;
class QListWidget;
class QPlainTextEdit;
class QPushButton;
class QTextBrowser;

struct Conversation {
    QString id, title;
    QJsonArray messages;  // [{role, content}]
    qint64 inTok = 0, outTok = 0;
    QDateTime updated;
};

class MainWindow : public QMainWindow {
    Q_OBJECT
public:
    explicit MainWindow(QWidget *parent = nullptr);

private:
    QString dataDir() const;
    void loadAll();
    void saveConv(int i);
    void refreshList();
    void newChat();
    void selectConv(int i);
    void deleteChat();
    void exportMarkdown();
    void openSettings();
    void sendMessage();
    void render();
    void updateStatus();
    void setBusy(bool busy);

    ApiClient m_api;
    QVector<Conversation> m_convs;
    int m_cur = -1;
    QString m_stream, m_error;
    int m_turnIn = 0, m_turnOut = 0;  // токены текущего запроса

    QListWidget *m_list;
    QTextBrowser *m_view;
    QPlainTextEdit *m_input;
    QPushButton *m_send, *m_stop;
    QLabel *m_status;
    QTimer m_renderTimer;
};
