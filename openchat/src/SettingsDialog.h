#pragma once
#include <QDialog>

class QComboBox;
class QDoubleSpinBox;
class QLineEdit;
class QPlainTextEdit;
class QSpinBox;

class SettingsDialog : public QDialog {
    Q_OBJECT
public:
    explicit SettingsDialog(QWidget *parent = nullptr);
    void accept() override;

private:
    QLineEdit *m_url, *m_key, *m_extra;
    QComboBox *m_auth, *m_model;
    QSpinBox *m_maxTok;
    QPlainTextEdit *m_system;
    QDoubleSpinBox *m_priceIn, *m_priceOut;
};
