# Розклад уроків та підручники 10-Б (автооновлення ДЗ щоранку о 09:00)

## Як запустити за 5 хвилин (безкоштовно на GitHub Pages)

1. Створи новий **публічний** репозиторій на GitHub (наприклад, `rozklad-10b`).
2. Завантаж усі файли з архіву в корінь репозиторію (`index.html`, `homework.json`, `scripts/sync_nz.py`, `.github/workflows/sync-nz.yml`, `README.md`).
3. Увімкни сайт: **Settings → Pages → Build and deployment → Source: Deploy from a branch → Branch: `main` / `/ (root)` → Save**.
4. Дозволь GitHub Actions оновлювати файл `homework.json`: **Settings → Actions → General → Workflow permissions → Read and write permissions → Save**.
5. Додай логін і пароль від `nz.ua` у зашифровані секрети:
   - **Settings → Secrets and variables → Actions → New repository secret**
   - `NZ_LOGIN` — твій логін на nz.ua
   - `NZ_PASSWORD` — твій пароль на nz.ua
6. Перевір роботу: **Actions → Sync NZ.UA Homework → Run workflow**.

Далі GitHub Actions сам щоранку по буднях (Пн–Пт) о **09:00 за київським часом** (`07:00 UTC`) оновлюватиме `homework.json`, і сайт автоматично показуватиме свіжі ДЗ без перекачування файлів.
