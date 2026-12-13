#include "MainWindow.h"
#include "SettingsDialog.h"

#include <QAction>
#include <QDir>
#include <QFile>
#include <QFileDialog>
#include <QHBoxLayout>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLabel>
#include <QListWidget>
#include <QMenuBar>
#include <QMessageBox>
#include <QPlainTextEdit>
#include <QPushButton>
#include <QScrollBar>
#include <QShortcut>
#include <QSplitter>
#include <QStandardPaths>
#include <QTextBrowser>
#include <QUuid>
#include <QVBoxLayout>
#include <algorithm>

MainWindow::MainWindow(QWidget *parent) : QMainWindow(parent) {
    setWindowTitle("OpenChat");

    // --- левая панель: список чатов
    auto *newBtn = new QPushButton(tr("+ Новый чат"));
    m_list = new QListWidget;
    auto *left = new QWidget;
    auto *leftLay = new QVBoxLayout(left);
    leftLay->setContentsMargins(4, 4, 4, 4);
    leftLay->addWidget(newBtn);
    leftLay->addWidget(m_list);

    // --- правая панель: переписка и ввод
    m_view = new QTextBrowser;
    m_view->setOpenExternalLinks(true);
    m_input = new QPlainTextEdit;
    m_input->setPlaceholderText(tr("Сообщение… (Ctrl+Enter — отправить)"));
    m_input->setFixedHeight(90);
    m_send = new QPushButton(tr("Отправить"));
    m_stop = new QPushButton(tr("Стоп"));
    m_stop->setEnabled(false);
    m_status = new QLabel;

    auto *btnRow = new QHBoxLayout;
    btnRow->addWidget(m_status, 1);
    btnRow->addWidget(m_stop);
    btnRow->addWidget(m_send);

    auto *right = new QWidget;
    auto *rightLay = new QVBoxLayout(right);
    rightLay->setContentsMargins(4, 4, 4, 4);
    rightLay->addWidget(m_view, 1);
    rightLay->addWidget(m_input);
    rightLay->addLayout(btnRow);

    auto *split = new QSplitter;
    split->addWidget(left);
    split->addWidget(right);
    split->setStretchFactor(1, 1);
    split->setSizes({240, 860});
    setCentralWidget(split);

    // --- меню
    auto *file = menuBar()->addMenu(tr("Файл"));
    auto *aNew = file->addAction(tr("Новый чат"), this, &MainWindow::newChat);
    aNew->setShortcut(QKeySequence::New);
    file->addAction(tr("Экспорт в Markdown…"), this, &MainWindow::exportMarkdown);
    file->addAction(tr("Удалить чат"), this, &MainWindow::deleteChat);
    file->addSeparator();
    file->addAction(tr("Настройки…"), this, &MainWindow::openSettings)->setShortcut(QKeySequence("Ctrl+,"));
    file->addAction(tr("Выход"), this, &QWidget::close)->setShortcut(QKeySequence::Quit);

    // --- сигналы
    connect(newBtn, &QPushButton::clicked, this, &MainWindow::newChat);
    connect(m_list, &QListWidget::currentRowChanged, this, [this](int row) {
        if (row >= 0 && row != m_cur && !m_api.busy()) selectConv(row);
    });
    connect(m_send, &QPushButton::clicked, this, &MainWindow::sendMessage);
    connect(m_stop, &QPushButton::clicked, &m_api, &ApiClient::abort);
    auto *sc = new QShortcut(QKeySequence("Ctrl+Return"), m_input);
    sc->setContext(Qt::WidgetShortcut);
    connect(sc, &QShortcut::activated, this, &MainWindow::sendMessage);

    m_renderTimer.setSingleShot(true);
    m_renderTimer.setInterval(60);  // не перерисовываем на каждый токен
    connect(&m_renderTimer, &QTimer::timeout, this, &MainWindow::render);

    connect(&m_api, &ApiClient::textDelta, this, [this](const QString &t) {
        m_stream += t;
        if (!m_renderTimer.isActive()) m_renderTimer.start();
    });
    connect(&m_api, &ApiClient::usage, this, [this](int in, int out) {
        m_turnIn = in;
        m_turnOut = out;
        updateStatus();
    });
    connect(&m_api, &ApiClient::finished, this, [this] {
        Conversation &c = m_convs[m_cur];
        if (!m_stream.isEmpty())
            c.messages.append(QJsonObject{{"role", "assistant"}, {"content", m_stream}});
        c.inTok += m_turnIn;
        c.outTok += m_turnOut;
        c.updated = QDateTime::currentDateTime();
        m_stream.clear();
        m_turnIn = m_turnOut = 0;
        saveConv(m_cur);
        setBusy(false);
        render();
        updateStatus();
    });
    connect(&m_api, &ApiClient::failed, this, [this](const QString &msg) {
        m_error = msg;
        // Уже учтённые токены прерванного запроса всё равно оплачиваются
        m_convs[m_cur].inTok += m_turnIn;
        m_convs[m_cur].outTok += m_turnOut;
        m_turnIn = m_turnOut = 0;
        saveConv(m_cur);
        setBusy(false);
        render();
        updateStatus();
    });

    loadAll();
    if (m_convs.isEmpty()) newChat(); else { refreshList(); selectConv(0); }
    updateStatus();
}

QString MainWindow::dataDir() const {
    const QString d = QStandardPaths::writableLocation(QStandardPaths::AppDataLocation) + "/chats";
    QDir().mkpath(d);
    return d;
}

void MainWindow::loadAll() {
    const auto files = QDir(dataDir()).entryInfoList({"*.json"}, QDir::Files);
    for (const auto &fi : files) {
        QFile f(fi.absoluteFilePath());
        if (!f.open(QIODevice::ReadOnly)) continue;
        const QJsonObject o = QJsonDocument::fromJson(f.readAll()).object();
        if (o["id"].toString().isEmpty()) continue;
        Conversation c;
        c.id = o["id"].toString();
        c.title = o["title"].toString();
        c.messages = o["messages"].toArray();
        c.inTok = o["inTok"].toInteger();
        c.outTok = o["outTok"].toInteger();
        c.updated = QDateTime::fromString(o["updated"].toString(), Qt::ISODate);
        m_convs.append(c);
    }
    std::sort(m_convs.begin(), m_convs.end(),
              [](const Conversation &a, const Conversation &b) { return a.updated > b.updated; });
}

void MainWindow::saveConv(int i) {
    const Conversation &c = m_convs[i];
    QJsonObject o{{"id", c.id},
                  {"title", c.title},
                  {"messages", c.messages},
                  {"inTok", c.inTok},
                  {"outTok", c.outTok},
                  {"updated", c.updated.toString(Qt::ISODate)}};
    QFile f(dataDir() + "/" + c.id + ".json");
    if (f.open(QIODevice::WriteOnly | QIODevice::Truncate))
        f.write(QJsonDocument(o).toJson(QJsonDocument::Compact));
}

void MainWindow::refreshList() {
    QSignalBlocker b(m_list);
    m_list->clear();
    for (const auto &c : m_convs) m_list->addItem(c.title.isEmpty() ? tr("Новый чат") : c.title);
    m_list->setCurrentRow(m_cur);
}

void MainWindow::newChat() {
    if (m_api.busy()) return;
    // не плодим пустые чаты
    if (!m_convs.isEmpty() && m_convs.first().messages.isEmpty()) { selectConv(0); return; }
    Conversation c;
    c.id = QUuid::createUuid().toString(QUuid::WithoutBraces);
    c.updated = QDateTime::currentDateTime();
    m_convs.prepend(c);
    refreshList();
    selectConv(0);
}

void MainWindow::selectConv(int i) {
    m_cur = i;
    m_stream.clear();
    m_error.clear();
    { QSignalBlocker b(m_list); m_list->setCurrentRow(i); }
    render();
    updateStatus();
    m_input->setFocus();
}

void MainWindow::deleteChat() {
    if (m_cur < 0 || m_api.busy()) return;
    if (QMessageBox::question(this, tr("Удалить чат"), tr("Удалить выбранный чат?")) != QMessageBox::Yes) return;
    QFile::remove(dataDir() + "/" + m_convs[m_cur].id + ".json");
    m_convs.remove(m_cur);
    m_cur = -1;
    if (m_convs.isEmpty()) newChat(); else { refreshList(); selectConv(0); }
}

void MainWindow::exportMarkdown() {
    if (m_cur < 0) return;
    const QString path = QFileDialog::getSaveFileName(this, tr("Экспорт"), "chat.md", "Markdown (*.md)");
    if (path.isEmpty()) return;
    QFile f(path);
    if (!f.open(QIODevice::WriteOnly)) return;
    QString md;
    for (const auto &v : m_convs[m_cur].messages) {
        const QJsonObject m = v.toObject();
        md += (m["role"].toString() == "user" ? "## You\n\n" : "## Claude\n\n") + m["content"].toString() + "\n\n";
    }
    f.write(md.toUtf8());
}

void MainWindow::openSettings() {
    SettingsDialog(this).exec();
    updateStatus();
}

void MainWindow::setBusy(bool busy) {
    m_send->setEnabled(!busy);
    m_stop->setEnabled(busy);
    m_list->setEnabled(!busy);
}

void MainWindow::sendMessage() {
    if (m_api.busy() || m_cur < 0) return;
    const QString text = m_input->toPlainText().trimmed();
    if (text.isEmpty()) return;

    const ApiConfig cfg = loadConfig();
    if (cfg.apiKey.isEmpty() || cfg.baseUrl.isEmpty()) {
        QMessageBox::information(this, tr("Нужна настройка"), tr("Укажите URL и API-ключ в настройках."));
        openSettings();
        return;
    }

    Conversation &c = m_convs[m_cur];
    c.messages.append(QJsonObject{{"role", "user"}, {"content", text}});
    if (c.title.isEmpty()) {
        c.title = text.simplified().left(40);
        refreshList();
    }
    c.updated = QDateTime::currentDateTime();
    m_input->clear();
    m_stream.clear();
    m_error.clear();
    m_turnIn = m_turnOut = 0;
    saveConv(m_cur);
    setBusy(true);
    render();
    m_api.send(cfg, c.messages);
}

void MainWindow::render() {
    if (m_cur < 0) return;
    QString md;
    for (const auto &v : m_convs[m_cur].messages) {
        const QJsonObject m = v.toObject();
        md += (m["role"].toString() == "user" ? "#### You\n\n" : "#### Claude\n\n") + m["content"].toString() + "\n\n";
    }
    if (m_api.busy() || !m_stream.isEmpty()) md += "#### Claude\n\n" + m_stream + (m_api.busy() ? " ▌" : "");
    if (!m_error.isEmpty()) md += "\n\n> **Ошибка:** " + m_error;
    m_view->setMarkdown(md);
    m_view->verticalScrollBar()->setValue(m_view->verticalScrollBar()->maximum());
}

void MainWindow::updateStatus() {
    if (m_cur < 0) return;
    const ApiConfig cfg = loadConfig();
    const Conversation &c = m_convs[m_cur];
    const qint64 in = c.inTok + m_turnIn, out = c.outTok + m_turnOut;
    QString s = tr("Токены: вход %1 / выход %2").arg(in).arg(out);
    if (cfg.priceIn > 0 || cfg.priceOut > 0)
        s += tr("  ≈ $%1").arg(in * cfg.priceIn / 1e6 + out * cfg.priceOut / 1e6, 0, 'f', 4);
    s += "  |  " + cfg.model;
    m_status->setText(s);
}
