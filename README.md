# CHERNIHIV RP — Правила (Arctic Christmas)

Единый свод правил сервера CHERNIHIV RP. Одностраничный сайт с поиском, UA/RU и зимней темой.

## Файлы

| Файл | Описание |
|------|----------|
| `index.html` | **Актуальная версия** — WebGL2 instanced billboard snow (SDF-кристаллы) |
| `original-canvas2d.html` | Предыдущая версия со Canvas 2D снегом |

Всё в одном HTML: стили, логика, данные правил, карта и ассеты встроены. Отдельный `npm install` не нужен.

## Запуск

Откройте `index.html` в браузере **или** поднимите локальный сервер:

```bash
npx serve .
# или
python3 -m http.server 8080
```

Нужен браузер с **WebGL2**. Если WebGL недоступен, снег просто не рисуется (остальной UI работает).

## Снег (WebGL)

- Instanced billboard quads (не `gl.POINTS`)
- Процедурные 6-лучевые кристаллы в fragment shader (SDF)
- `fwidth` AA, taper-лучи, дендриты
- На экране выбора языка и на странице правил
- Переключатель снега + `prefers-reduced-motion` + `localStorage`

## GitHub Pages

1. Создайте репозиторий
2. Залейте содержимое этой папки в корень (или в `docs/`)
3. Settings → Pages → Source: Deploy from branch → `main` / root (или `/docs`)

После деплоя сайт будет доступен по `https://<user>.github.io/<repo>/`.

## Язык

UA / RU переключатель, выбор сохраняется в `localStorage` (`chernihiv-rules-language`).

© 2026 CHERNIHIV RP
