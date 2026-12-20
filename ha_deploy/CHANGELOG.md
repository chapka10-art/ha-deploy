# 0.3.0

- Добавлены экспорт манифеста SHA-256, контроль состава пакета и проверка повторяющихся имён без учёта регистра.
- Добавлены локальные JSON-копии, проверка целостности и восстановление файлов в браузере.
- Добавлено отдельное подключение Google Drive через rclone с постоянным профилем. Поддерживаются четыре настраиваемые папки, получение списков, чтение пакетов, сохранение новых версий, копий и отчётов.
- Добавлен сервер Python с ограничением входа через Ingress. Настройки и журнал сохраняются в SQLite в /data/ha_deploy. Старый журнал браузера не импортируется.
- Обновлены диагностика, экспорт отчёта и очистка журнала.
- Сохранены построчное сравнение и ручной запуск. Доступ к устройствам и конфигурации HA не требуется.

# 0.2.0

Multi-file local package review and SHA-256 manifest comparison (HTTPS required). No archive extraction or cloud connection.

# 0.1.0

Local text-file comparison, bounded browser journal, diagnostic report export. No cloud integration, no HA configuration writes. Runtime testing pending.
