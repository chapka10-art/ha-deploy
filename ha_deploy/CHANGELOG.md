# 0.3.0

- Добавлены экспорт манифеста SHA-256, контроль состава пакета и проверка повторяющихся имён без учёта регистра.
- Добавлены локальные JSON-копии, проверка целостности и восстановление файлов в браузере.
- Добавлены создание, список и чтение копий Google Drive по временному OAuth-токену.
- Обновлены диагностика, экспорт отчёта и очистка журнала. Для журнала используется новый ключ localStorage.
- Сохранены построчное сравнение и ручной запуск. Доступ к устройствам и конфигурации HA не требуется.

# 0.2.0

Multi-file local package review and SHA-256 manifest comparison (HTTPS required). No archive extraction or cloud connection.

# 0.1.0

Local text-file comparison, bounded browser journal, diagnostic report export. No cloud integration, no HA configuration writes. Runtime testing pending.
