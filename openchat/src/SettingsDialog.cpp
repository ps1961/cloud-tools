#include "SettingsDialog.h"
#include "ApiClient.h"

#include <QComboBox>
#include <QDialogButtonBox>
#include <QDoubleSpinBox>
#include <QFormLayout>
#include <QLabel>
#include <QLineEdit>
#include <QPlainTextEdit>
#include <QSpinBox>
#include <QVBoxLayout>

SettingsDialog::SettingsDialog(QWidget *parent) : QDialog(parent) {
    setWindowTitle(tr("Настройки"));
    setMinimumWidth(520);
    const ApiConfig c = loadConfig();

    m_url = new QLineEdit(c.baseUrl);
    m_url->setPlaceholderText("https://api.anthropic.com  или адрес вашего шлюза");
    m_auth = new QComboBox;
    m_auth->addItems({"x-api-key", "Bearer"});
    m_auth->setCurrentText(c.authScheme);
    m_key = new QLineEdit(c.apiKey);
    m_key->setEchoMode(QLineEdit::Password);
    m_extra = new QLineEdit(c.extraHeader);
    m_extra->setPlaceholderText("Имя: значение  (необязательно, например для учёта на шлюзе)");
    m_model = new QComboBox;
    m_model->setEditable(true);
    m_model->addItems({"claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"});
    m_model->setCurrentText(c.model);
    m_maxTok = new QSpinBox;
    m_maxTok->setRange(1, 128000);
    m_maxTok->setValue(c.maxTokens);
    m_system = new QPlainTextEdit(c.system);
    m_system->setFixedHeight(80);
    m_priceIn = new QDoubleSpinBox;
    m_priceOut = new QDoubleSpinBox;
    for (auto *p : {m_priceIn, m_priceOut}) {
        p->setRange(0, 10000);
        p->setDecimals(3);
        p->setPrefix("$ ");
    }
    m_priceIn->setValue(c.priceIn);
    m_priceOut->setValue(c.priceOut);

    auto *form = new QFormLayout;
    form->addRow(tr("Базовый URL"), m_url);
    form->addRow(tr("Схема авторизации"), m_auth);
    form->addRow(tr("API-ключ"), m_key);
    form->addRow(tr("Доп. заголовок"), m_extra);
    form->addRow(tr("Модель"), m_model);
    form->addRow(tr("Макс. токенов ответа"), m_maxTok);
    form->addRow(tr("Системный промпт"), m_system);
    form->addRow(tr("Цена входа, за 1 млн токенов"), m_priceIn);
    form->addRow(tr("Цена выхода, за 1 млн токенов"), m_priceOut);

    auto *note = new QLabel(tr("Цены задайте по актуальной странице тарифов: они нужны только для "
                               "оценки расходов в строке состояния."));
    note->setWordWrap(true);
    auto *btns = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
    connect(btns, &QDialogButtonBox::accepted, this, &SettingsDialog::accept);
    connect(btns, &QDialogButtonBox::rejected, this, &SettingsDialog::reject);

    auto *lay = new QVBoxLayout(this);
    lay->addLayout(form);
    lay->addWidget(note);
    lay->addWidget(btns);
}

void SettingsDialog::accept() {
    ApiConfig c;
    c.baseUrl = m_url->text().trimmed();
    c.authScheme = m_auth->currentText();
    c.apiKey = m_key->text().trimmed();
    c.extraHeader = m_extra->text().trimmed();
    c.model = m_model->currentText().trimmed();
    c.maxTokens = m_maxTok->value();
    c.system = m_system->toPlainText();
    c.priceIn = m_priceIn->value();
    c.priceOut = m_priceOut->value();
    saveConfig(c);
    QDialog::accept();
}
