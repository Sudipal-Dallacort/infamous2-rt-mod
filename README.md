# infamous2-rt-mod
Lighting modification for the Sami Alenazi's inFAMOUS 2 port (created using version 0.7.7)
ENG:
Lighting modification for the inFAMOUS 2 port (created for version 0.7.7)

Installation
1. Install the game as usual (using Setup.cmd) and ensure it launches correctly.
2. Place the `RT_MOD` folder inside the game directory, alongside the `engine` folder.
3. Run the following files in order: `1_apply_patch.bat`, `2_build.bat`, and `3_run.bat`.
Requires Git and Python (with Python added to your system PATH).

From then on, launch the game using `3_run.bat`. If the port is updated, repeat all three steps.

Reverting Changes
Copy `work\port\build\Infamous2Recomp.exe.stock` and overwrite `Infamous2Recomp.exe` with it.
(This backup file is created the first time you run `3_run.bat`, provided the original, unmodified engine was present.)
Alternatively, simply run `Setup.cmd` again.

If an update modifies the same sections of code, the patch and the backup scripts may no longer be compatible. In such cases, the source code remains unchanged; please provide Claude with the text from the console window, this archive, and the updated source code.

This engine build does not include DLSS or FSR 3.1/4 support. Stage 3 (world ray tracing) is not enabled.

Showcase: https://youtu.be/fUgAfR6rlHo?si=uJLVGwNMgdY_OdT9
THIS MOD WAS CREATED USING THE FREE VERSION OF CLAUDE!!!

## Lighting and Effects — Optimal Visual Quality

| Setting | Value |
|---|---|
| Ambient Occlusion | **Ray Traced** |
| Bounce Light | **200%** |
| Bounce Light Rays | **16** |
| Sky Light | **Off-45%** |
| Cinematic Lighting | **Off** |
| Ray Traced Light Shadows | **On** |
| Light Source Bounce | **165%** |
| Bounce Limit | **Auto** |
| Bounce Spread | **+200%** |
| Glow and Blur | **Render Resolution** |

### Configuration Goals
- Maximum visual fidelity.
- Ray-traced ambient occlusion.
- Ray-traced light shadows.
- Enhanced indirect illumination.
- Increased light bouncing.
- Improved lighting realism.
- High-quality rendering without artificial cinematic lighting.



RU:
Модификация освещения для порта inFAMOUS 2 (сделана на версии 0.7.7)

Установка
1. Установите игру как обычно (Setup.cmd) и убедитесь, что она запускается.
2. Положите папку RT_MOD внутрь папки игры, рядом с папкой engine.
3. Запустите по очереди: 1_apply_patch.bat, 2_build.bat, 3_run.bat.
Нужны git и Python (python в PATH).

Дальше играйте через 3_run.bat. После обновления порта повторите все три шага.

Откат
Скопируйте work\port\build\Infamous2Recomp.exe.stock поверх Infamous2Recomp.exe
(копия появляется при первом запуске 3_run.bat, если там стоял стоковый движок)
или повторно запустите Setup.cmd.

Если обновление изменило те же участки кода, патч и запасные скрипты могут не
подойти. Тогда исходники не меняются: пришлите Claude текст из окна, этот архив
и новые исходники.

В своей сборке движка нет DLSS и FSR 3.1/4. Этап 3 (трассировка в мире) не включён.
Пример работы нового освещения: https://youtu.be/fUgAfR6rlHo?si=uJLVGwNMgdY_OdT9

МОД БЫЛ СДЕЛАН С ПОМОЩЬЮ БЕСПЛАТНОГО CLAUDE

## Освещение и эффекты — Оптимальное качество изображения

| Настройка | Значение |
|---|---|
| Ambient Occlusion (Затенение окружающей среды) | **Трассировка лучей (Ray Traced)** |
| Bounce Light (Отражённый свет) | **200%** |
| Bounce Light Rays (Лучи отражённого света) | **16** |
| Sky Light (Небесное освещение) | **Выкл. — 45%** |
| Cinematic Lighting (Кинематографическое освещение) | **Выкл.** |
| Ray Traced Light Shadows (Трассировка теней от источников света) | **Вкл.** |
| Light Source Bounce (Отражение света от источников) | **165%** |
| Bounce Limit (Ограничение отражений света) | **Авто** |
| Bounce Spread (Распространение отражённого света) | **+200%** |
| Glow and Blur (Свечение и размытие) | **Разрешение рендеринга** |

### Цели конфигурации
- Максимальная визуальная точность.
- Трассировка лучей для затенения окружающей среды.
- Трассировка лучей для теней от источников света.
- Улучшенное непрямое освещение.
- Увеличенное количество отражений света.
- Повышенная реалистичность освещения.
- Высокое качество изображения без искусственного кинематографического освещения.
