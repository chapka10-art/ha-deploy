# HA Deploy 0.3.0 · локальная проверка

Рабочая папка и корень Git — `C:\Users\Administrator\ha-deploy`. Ветка `release/0.3.0`, исходная версия 0.2.0 на `e20e8d7aec3214d9e396f33262be79aac1254200`. Контрольный прогон кода проведён на `c2b436c`. Итоговый коммит добавляет документацию. Полный SHA выпуска можно получить через `git rev-parse HEAD` в восстановленной ветке.

**Решение для администратора.** Код передаётся для стендовой сборки. Готовность по всему разделу 19 пока не подтверждена. На рабочей машине отсутствует Docker CLI. Администратор перенёс сборку на стенд. Публикация, подключение реального Drive и изменения действующего HA не выполнялись.

## Соответствие [техническому заданию](TZ-0.3.0.md)

| № | Раздел | Состояние и подтверждение |
|---|---|---|
| 1 | Общие сведения | Сохранены имя, slug, репозиторий и версия 0.3.0 в config.yaml |
| 2 | Назначение | Пакеты, облачный обмен и ручная установка. Записи в действующую конфигурацию нет |
| 3 | Архитектура | Python, HTML/CSS/JS, SQLite, отдельный профиль rclone. В исходниках нет зависимости от INZEKO Deploy. Контейнер требует сборки |
| 4 | Google Drive | Настройки четырёх папок, авторизация, чтение, запись и обработка ошибок проверены на имитации. Реальная авторизация отложена |
| 5 | Обновления | В Edge проверены выбор 1.10.0 вместо 1.9.0, ручной выбор и повреждённый архив. Эталоны проверены тестами сервера |
| 6 | Формат | [Профиль ZIP](../PACKAGES.md), [проверенный пример](../examples/demo-1.0.0.zip) |
| 7 | Проверка | Проверены структура, имена, ссылки, размеры, коэффициент сжатия, состав, CRC и SHA-256 |
| 8 | Сравнение | Четыре категории, построчная разница, просмотр изображений, отсутствие выполнения JS. Предпросмотр ограничен |
| 9 | Установка | Скачивание и запись проверенного ZIP в имитацию архива. Замена файлов остаётся за администратором |
| 10 | Резервные копии | Создание, хранение, проверка, сравнение и восстановление ZIP. Неудачная отправка сохраняет локальную копию |
| 11 | Диагностика | Сервер, версия, SQLite, свободное место, пакеты, очередь, чтение и тестовая запись. Сохранение и отправка отчёта проверены с имитацией |
| 12 | Журнал | ID, время, тип, проект и версия при наличии, статус, длительность, результат, ошибка, фильтры, JSON. Проверен перезапуск |
| 13 | Фоновые задачи | HTTP 202, очередь, опрос состояния, защита от дублей, повтор чтения, тайм-аут, отчёты прерванных операций |
| 14 | Интерфейс | Восемь разделов и навигация во время операции проверены в Edge |
| 15 | Оформление | Русский интерфейс, прямоугольные элементы, тёмная тема. Проверены обработчики кнопок и горизонтальное переполнение на трёх размерах |
| 16 | Home Assistant | YAML, разрешения, путь Ingress и миграция проверены локально. Установка, обновление и фактический запуск на HA OS ожидают стенда |
| 17 | Испытания | Протокол ниже. Сборка Docker и испытания на оборудовании не выполнены |
| 18 | Сохранение | Локальные этапы в Git. SHA, ZIP, Bundle и проверка восстановления фиксируются после коммита документации |
| 19 | Готовность | Локальный запуск подтверждён. До решения о публикации нужны сборка и испытания на Raspberry Pi, проверка Drive и действий с реальными правами |
| 20 | Итог | ТЗ, AGENTS.md, протокол, список файлов и [инструкция обновления](../README.md) сохранены в проекте. Реквизиты архивов приведены в итоговом сообщении |

## Испытания на Windows

- Python 3.14.5. Синтаксис 14 файлов проверен компиляцией. 28 тестов unittest завершились успешно.
- Node.js 24.24.0. Проверка синтаксиса 9 файлов JS и MJS и 7 тестов выполнены успешно.
- PyYAML 6.0.3. Оба YAML прочитаны, сверены идентификатор, версия, URL, архитектуры, параметры панели, Ingress и отсутствие расширенных прав. Это проверка проектных ожиданий, не полный валидатор Supervisor.
- Edge. Отдельные прогоны 1280 × 800, 768 × 1024 и 390 × 844 прошли во фрейме под /ingress/test/. В каждом проверены перенос журнала и повторный импорт, навигация, ZIP, сравнение, резервное копирование, журнал, настройки, отчёт, макет Drive, просмотр SVG, безопасный показ JS и скачивание. Проверено наличие обработчиков всех кнопок. Действия с настоящими учётными данными не выполнялись.
- Настройки, отчёт, журнал и ZIP сохранились между двумя независимыми запусками Python с одной временной папкой.
- Docker. Попытка запуска docker build остановилась до начала сборки, команда отсутствует. Статическая проверка состава образа и ограничения входящих подключений прошла.
- Тесты не затрагивали реальное оборудование, файлы HA и реальный Google Drive. Сценарии с имитацией заменяют вызовы rclone.

### Фактический вывод тестов

```text
test_duplicates_and_failure (test_operations.OperationsTests.test_duplicates_and_failure) ... ok
test_full_diagnostics (test_operations.OperationsTests.test_full_diagnostics) ... ok
test_interrupted_job (test_operations.OperationsTests.test_interrupted_job) ... ok
test_limits_and_retry (test_operations.OperationsTests.test_limits_and_retry) ... ok
test_migration (test_operations.OperationsTests.test_migration) ... ok
test_offline_copy_and_restore (test_operations.OperationsTests.test_offline_copy_and_restore) ... ok
test_reports_redaction_and_persistence (test_operations.OperationsTests.test_reports_redaction_and_persistence) ... ok
test_differences (test_packages.PackageTests.test_differences) ... ok
test_duplicates_and_structure (test_packages.PackageTests.test_duplicates_and_structure) ... ok
test_invalid_manifest (test_packages.PackageTests.test_invalid_manifest) ... ok
test_limits (test_packages.PackageTests.test_limits) ... ok
test_roundtrip (test_packages.PackageTests.test_roundtrip) ... ok
test_unsafe_members (test_packages.PackageTests.test_unsafe_members) ... ok
test_image_context (test_release.ReleaseTests.test_image_context) ... ok
test_ingress_peer (test_release.ReleaseTests.test_ingress_peer) ... ok
test_process_restart (test_release.ReleaseTests.test_process_restart) ... ok
test_backup (test_reviews.ReviewTests.test_backup) ... ok
test_cloud_catalog_limits (test_reviews.ReviewTests.test_cloud_catalog_limits) ... ok
test_drive_checks (test_reviews.ReviewTests.test_drive_checks) ... ok
test_persistent_comparison_and_approval (test_reviews.ReviewTests.test_persistent_comparison_and_approval) ... ok
test_reference_and_cloud_replacement (test_reviews.ReviewTests.test_reference_and_cloud_replacement) ... ok
test_endpoints (test_server.HTTPTests.test_endpoints) ... ok
test_isolation (test_server.HTTPTests.test_isolation) ... ok
test_repeat_http_and_report (test_server.HTTPTests.test_repeat_http_and_report) ... ok
test_cloud (test_storage.StorageTests.test_cloud) ... ok
test_paths (test_storage.StorageTests.test_paths) ... ok
test_persistence (test_storage.StorageTests.test_persistence) ... ok
test_profile (test_storage.StorageTests.test_profile) ... ok

----------------------------------------------------------------------
Ran 28 tests in 5.473s

OK
Python syntax OK 14
✔ line positions and text restrictions (1.2575ms)
✔ known digest and manifest mismatch (11.3837ms)
✔ unsafe packages rejected (0.8197ms)
✔ binary backup round trip and tampering (6.8732ms)
✔ Ingress transport restricts origin and redirects (25.6657ms)
✔ binary read and redacted errors (1.6769ms)
✔ release metadata and minimal add-on options (3.7688ms)
ℹ tests 7
ℹ suites 0
ℹ pass 7
ℹ fail 0
ℹ cancelled 0
ℹ skipped 0
ℹ todo 0
ℹ duration_ms 130.0194
JS syntax OK 9
Python 3.14.5
v24.24.0
```

## Найденные проблемы и исправления

- HTTP-запросы могли сбрасываться при непрочитанном теле. Исправлена отправка GET и обработка отклонённых POST с небольшим телом.
- Синхронный обработчик блокировал интерфейс. Задачи выполняются отдельно, при повторе активной операции возвращается прежний ID. Тест проверяет ответ, отчёт и запуск новой операции.
- Старая история 0.2.0 находилась в localStorage. Предусмотрен перенос из того же браузера или из TXT. Время, тип и статус сохраняются, произвольные сообщения ошибок и имена файлов исключены.
- Проверка внешнего размера окна не гарантировала мобильную ширину. Тест теперь измеряет реальный размер фрейма и проверяет работу под префиксом.
- Профиль rclone остаётся в закрытом каталоге /data без шифрования на уровне приложения. Защищайте резервные копии и не публикуйте Bundle с историей без проверки метаданных.

## Проверки администратора

1. На Docker-стенде выполнить [сборку](../README.md) для linux/arm64. Убедиться, что образ содержит rclone, процесс сбросил права, SQLite создаётся и сохраняется. Сборка amd64 требует соответствующего стенда. Поддержка armv7 не подтверждена.
2. На отдельной Raspberry Pi с HA OS проверить установку через репозиторий, обновление 0.2.0 без удаления, Ingress, загрузку ZIP предельного размера, права доступа, перезагрузку и сохранность /data. Проверить перенос TXT.
3. Только после авторизации администратором проверить профиль Drive, все четыре каталога, загрузку, выгрузку, повторное чтение и сетевую ошибку. Для этой проверки Raspberry Pi не обязательна, но нужен реальный аккаунт.
4. После согласования отправить release/0.3.0 для проверки. Слияние, публикация и проверка опубликованных файлов — отдельные действия.

## Изменения относительно main

A — добавлено, M — изменено. repository.yaml проверен и оставлен без изменений. Каталог preview не изменялся.

```text
A	.gitignore
A	AGENTS.md
A	PACKAGES.md
A	docs/RELEASE-0.3.0.md
A	docs/TZ-0.3.0.md
A	examples/demo-1.0.0.zip
A	ha_deploy/.dockerignore
A	ha_deploy/app.js
A	ha_deploy/core.js
A	ha_deploy/dashboard.js
A	ha_deploy/drive.js
A	ha_deploy/jobs.py
A	ha_deploy/operations.py
A	ha_deploy/packages.py
A	ha_deploy/panels.js
A	ha_deploy/reviews.py
A	ha_deploy/server.py
A	ha_deploy/storage.py
A	tests/browser.mjs
A	tests/browser_backend.py
A	tests/check_yaml.py
A	tests/core.test.mjs
A	tests/drive.test.mjs
A	tests/isolation.test.mjs
A	tests/test_operations.py
A	tests/test_packages.py
A	tests/test_release.py
A	tests/test_reviews.py
A	tests/test_server.py
A	tests/test_storage.py
M	README.md
M	ha_deploy/CHANGELOG.md
M	ha_deploy/Dockerfile
M	ha_deploy/config.yaml
M	ha_deploy/index.html
```
