# Notes, gotchas & lessons

*(English first, Ukrainian below — [Українською ↓](#нотатки-підводні-камені-й-уроки))*

Hard-won details that cost us hours and may save you some.

## Tooling (macOS)
* **Build `rkdeveloptool` with 2 fixes:** in `main.cpp` make `int nSectorSize` →
  `const int nSectorSize` (2 spots, VLA `-Werror`); in `RKComm.h` set
  `#define CMD_TIMEOUT 20000` (default `0` = infinite hang on a failed transfer).
* **Maskrom USB timing trick:** libusb on Apple Silicon won't deliver the Maskrom vendor
  control transfer unless USB is (re)plugged **after** the board is already in Maskrom. If
  `db` says `Downloading bootloader failed!`, unplug/replug and retry. A USB2 hub helps.
* **`rkdeveloptool pack` reads `./config.ini`** from the current dir (it ignores a path
  argument). The rkbin `RK3328MINIALL.ini` has `LOADER1/LOADER2` off-by-one for pack →
  renumber to `LOADER0/LOADER1`.
* **`boot_merger` is an x86-64 Linux binary** — it won't run on macOS or on the arm64 box.
  Use `rkdeveloptool pack` to build RKFW loaders instead.

## Boot & flashing gotchas
* **Short the eMMC CLK only *momentarily*.** Grounding it permanently makes eMMC invisible,
  which breaks anything that needs to *write* eMMC (installer, `wl`).
* **SD boot works, but a stock eMMC bootloader hijacks it** — vendor U-Boot 2017.09 runs and
  tries the Android flow on your Armbian SD, then fails. Fix: zero eMMC sector 64, or CLK-short.
* **This install is MAINLINE U-Boot** (idbloader TPL+SPL @ sector 64 → `u-boot.itb` FIT @
  16384 → trust @ 24576). **Do not `rkdeveloptool ul` a vendor RKFW loader onto it** — the
  vendor miniloader can't load a `u-boot.itb`, and the box will appear completely dead
  (recoverable only via Maskrom). To change the DDR frequency, edit the existing idbloader
  in place instead (see the main README, section 6).

## DDR overclock — the traps
* **Frequency is 6× little-endian uint16 = MHz** inside the DDR TPL blob (`333=4D01`,
  `666=9A02`, `800=2003`). In our working idbloader the field sits at `0x4c48`.
* **The generic rkbin `rk3328_ddr_v1.22` blob fails training above 333** here
  (`rd addr … 0xFFFFFFFF … ERR`). The board's own **v1.16** blob trains fine at 666/800.
* **`ddrbin_tool.py` cannot change DDR frequency on RK3328** (its own compat table marks
  freq as `X`). 2T mode is already enabled in the blobs; vref/eye-scan tuning is unsupported
  for RK3328. So there is no software lever to "rescue" a bad frequency — pick the right blob.
* **The `db`-test trap:** you can build an RKFW loader with an external-TPL blob (v1.15/v1.16)
  as `CODE471` and `rkdeveloptool db` it to *test* DDR training. The DDR **will** train (UART
  prints `OUT`), but the vendor `usbplug` (`CODE472`) can't take the handoff from these blobs,
  so `rl`/`wl` afterwards **fail** — which looks like the frequency failed but didn't.
  **Judge training by the UART `OUT` vs `ERR`, not by whether `rl` works.** (MiniLoaderAll's
  native vendor blob hands off fine, which is why it's used for the actual `wl` flashing.)
* **Bandwidth plateaus after 666 MHz** — the single-channel 32-bit controller and the CPU
  become the bottleneck, so 800 MHz adds almost nothing over 666.
* `mtest` is **not** compiled into Armbian's U-Boot; use `mw.l` + `cmp.l` for pattern tests.

## The debugging journey — a cautionary tale 🎭
Before the RT9045 was found, we burned days on **software theories that were all wrong**:

1. *"Corrupt Armbian image"* — ruled out: reproduced on 3 different images (Armbian k6.18,
   k6.3.13, Debian-minimal).
2. *"Bad RAM chips"* — ruled out: U-Boot CRC pattern tests (6 patterns, 64 MB) were 100 % clean.
3. *"Weak CPU silicon bin / DVFS instability"* — capping CPU frequency *seemed* to help.
4. *"CPU deep-idle bug"* — `cpuidle.off=1` reduced the crash rate, so we believed it.

Every one of those mitigations "worked" a little — because they all **reduced load, heat and
state transitions**, which indirectly eased a marginal DDR **termination** rail. They were
treating a symptom. The actual fault was a dying **RT9045 VTT regulator** (README §5), and it
explained every confusing detail at once: crashes in random subsystems, garbage backtraces,
`memtester` passing its own region while the kernel corrupted around it, and the ~15-minute
time-to-crash (regulator thermal shutdown).

> **Lesson:** when memory corruption lands in a *different* place every time and mitigations
> only ever *reduce* (never eliminate) it, stop patching software and put a multimeter on the
> DRAM power and **termination (VTT ≈ VDDQ/2)** rails.

## Wi-Fi (AP6330 / BCM4330)
The module is an **AP6330 = Broadcom BCM4330** (SDIO id `0x4330`). It **works out of the box** —
`armbian-firmware` already ships `brcmfmac4330-sdio.bin` and the board NVRAM (symlink
`brcmfmac4330-sdio.rockchip,rk3318-box.txt → brcmfmac-ap6330-sdio.txt`). `wlan0` comes up and
scans fine; it just needs to connect:
```sh
nmcli dev wifi connect "<SSID>" password "<password>"   # NM then auto-reconnects on boot
```
Two dmesg lines are **cosmetic** and safe to ignore: `no clm_blob available` (slightly limited
channel list) and `brcmf_p2p_create_p2pdev: timeout … err=-5` (Wi-Fi-Direct iface fails; normal
station mode is unaffected).

## armbian-config "infinite loading"
`armbian-config` isn't in apt for this franken-Debian (candidate `none`, even with
`apt.armbian.com` configured), so it was installed from source (`armbian/configng`, assembled
with `config-assemble.sh -p`). configng finds its libs relative to `$0`, so the launcher must
run from its real path — put the small `exec` wrapper at **`/usr/local/bin/armbian-config`**.

The trap we hit: the wrapper content (`exec /opt/configng/bin/armbian-config`) got written into
**`/opt/configng/bin/armbian-config` itself** — i.e. the real launcher now exec'd *itself* →
an infinite loop that shows up as endless "loading". Fix:
```sh
git -C /opt/configng checkout -- bin/armbian-config   # restore the real launcher
```
Never overwrite `/opt/configng/bin/armbian-config`; only `/usr/local/bin/armbian-config` is the wrapper.

## Practical
* **One USB port?** You can't watch UART and drive `rkdeveloptool` at the same time. Test by
  flashing to eMMC and reading the UART on a normal reboot, not by `db` + live watch.

---

<a name="нотатки-підводні-камені-й-уроки"></a>
# Нотатки, підводні камені й уроки

Деталі, які коштували нам годин, — хай зекономлять ваші.

## Інструменти (macOS)
* **`rkdeveloptool` збирається з двома правками:** у `main.cpp` замініть `int nSectorSize` на
  `const int nSectorSize` (два місця — масив змінної довжини не проходить `-Werror`); у
  `RKComm.h` поставте `#define CMD_TIMEOUT 20000` (типове значення `0` означає, що невдала
  передача висне назавжди).
* **Фокус із USB для Maskrom:** libusb на Apple Silicon не передає керівну команду Maskrom,
  доки USB не перепідключити **вже після** входу плати в Maskrom. Якщо `db` пише
  `Downloading bootloader failed!` — витягніть і вставте кабель, потім повторіть. USB2-хаб
  теж допомагає.
* **`rkdeveloptool pack` читає лише `./config.ini`** з поточної теки (шлях у аргументі
  ігнорує). У файлі `RK3328MINIALL.ini` з rkbin індекси `LOADER1/LOADER2` зсунуті на одиницю —
  для pack перейменуйте їх на `LOADER0/LOADER1`.
* **`boot_merger` — двійковий файл x86-64 Linux**: не запуститься ні на macOS, ні на самій
  приставці (arm64). Використовуйте `rkdeveloptool pack`.

## Завантаження і прошивання
* **Замикайте CLK на eMMC лише *на мить*.** Якщо заземлити його постійно, eMMC зникає з
  системи — і ламається все, що має на нього *писати* (інсталятор, команда `wl`).
* **Завантаження з SD працює, але заводський завантажувач на eMMC його перехоплює:**
  стартує вендорний U-Boot 2017.09, пробує запустити Android з вашої картки з Armbian і падає.
  Виправлення: занулити сектор 64 на eMMC або замкнути CLK на час старту.
* **Тут встановлений mainline U-Boot** (idbloader TPL+SPL у секторі 64 → `u-boot.itb` (FIT) у
  16384 → trust у 24576). **Не заливайте поверх нього вендорний RKFW-завантажувач через
  `rkdeveloptool ul`** — вендорний miniloader не вміє запускати `u-boot.itb`, і приставка
  перестане подавати ознаки життя (відновлення лише через Maskrom).

## Розгін памʼяті — пастки
* **Частота — це шість 16-бітних чисел (little-endian) зі значенням у МГц** усередині
  DDR-блоба (`333 = 4D 01`, `666 = 9A 02`, `800 = 20 03`). У нашому робочому idbloader це поле
  за зсувом `0x4c48`.
* **Універсальний блоб `rk3328_ddr_v1.22` з rkbin не тренує памʼять вище 333 МГц** на цій
  платі (`… 0xFFFFFFFF … ERR`). Рідний блоб плати **v1.16** чисто тренується на 666 і 800.
* **`ddrbin_tool.py` не вміє змінювати частоту DDR для RK3328** (у його таблиці сумісності
  частота позначена `X`). Режим 2T у блобі вже ввімкнено, а підбір vref для RK3328 не
  підтримується. Тобто програмного важеля «витягнути» невдалу частоту немає — треба просто
  правильний блоб.
* **Пастка тесту через `db`:** можна зібрати RKFW-завантажувач із блобом v1.15/v1.16 у ролі
  `CODE471` і завантажити його командою `db`, щоб *перевірити* тренування. Памʼять
  **натренується** (UART надрукує `OUT`), але вендорний `usbplug` (`CODE472`) не вміє приймати
  керування від цих блобів, тому наступні `rl`/`wl` **падають** — виглядає як провал частоти,
  хоча це не він. **Про тренування судіть за `OUT`/`ERR` на UART, а не за результатом `rl`.**
  (Рідний блоб усередині MiniLoaderAll передає керування нормально — тому для справжнього
  запису беруть саме його.)
* **Пропускна здатність виходить на плато після 666 МГц** — межею стає одноканальний
  32-бітний контролер і процесор, тож 800 МГц майже нічого не додає.
* `mtest` в U-Boot від Armbian **не** вкомпільований; для тестів патернами — `mw.l` + `cmp.l`.

## Історія діагностики — повчальна 🎭
Поки не знайшовся RT9045, ми змарнували дні на **хибні програмні версії**:

1. *«Пошкоджений образ Armbian»* — відпало: те саме на трьох різних образах.
2. *«Браковані чипи памʼяті»* — відпало: тести патернів із CRC в U-Boot чисті на 100 %.
3. *«Невдалий екземпляр чипа / нестабільне керування частотою»* — обмеження частоти
   процесора *наче* допомагало.
4. *«Помилка глибокого сну процесора»* — `cpuidle.off=1` зменшив кількість збоїв, і ми в це
   повірили.

Кожен із цих обхідних заходів «трохи допомагав» — бо всі вони **зменшували навантаження,
нагрів і перемикання станів**, а це опосередковано розвантажувало ледь живу **термінацію**
памʼяті. Ми лікували симптом. Справжньою причиною був вмираючий **стабілізатор VTT RT9045**
(README, розділ 5), і вона одним махом пояснила все: збої у випадкових підсистемах,
безглузді стеки викликів, `memtester`, що чисто проходить свою ділянку, поки ядро поруч
сипеться, і стабільні ~15 хвилин до збою (перегрів і термозахист стабілізатора).

> **Урок:** якщо памʼять псується щоразу в *іншому* місці, а обхідні заходи лише
> *зменшують* збої, але ніколи не прибирають їх повністю, — облиште правити софт і виміряйте
> мультиметром живлення памʼяті та **термінацію (VTT ≈ VDDQ/2)**.

## Wi-Fi (AP6330 / BCM4330)
Модуль — **AP6330, тобто Broadcom BCM4330** (SDIO id `0x4330`). **Працює одразу**:
`armbian-firmware` вже містить `brcmfmac4330-sdio.bin` і калібрувальний файл для цієї плати
(символьне посилання `brcmfmac4330-sdio.rockchip,rk3318-box.txt → brcmfmac-ap6330-sdio.txt`).
Інтерфейс `wlan0` піднімається і сканує мережі — лишається тільки підключитися:
```sh
nmcli dev wifi connect "<назва мережі>" password "<пароль>"   # далі система підключатиметься сама
```
Два рядки в dmesg — **несуттєві**, не зважайте: `no clm_blob available` (трохи коротший список
каналів) і `brcmf_p2p_create_p2pdev: timeout … err=-5` (не створюється інтерфейс Wi-Fi Direct;
звичайне підключення до роутера працює як слід).

## armbian-config і «нескінченне завантаження»
`armbian-config` для цієї збірки немає в apt (кандидата немає навіть із під'єднаним
`apt.armbian.com`), тому його ставили з вихідників (`armbian/configng`, збірка
`config-assemble.sh -p`). configng шукає свої бібліотеки відносно шляху запуску, тож запускати
його треба зі справжнього місця — а в **`/usr/local/bin/armbian-config`** покласти маленьку
обгортку з `exec`.

Пастка, в яку ми втрапили: вміст обгортки (`exec /opt/configng/bin/armbian-config`) випадково
потрапив у **сам `/opt/configng/bin/armbian-config`** — і справжній запускач почав нескінченно
запускати *сам себе*. Зовні це виглядає як вічне «завантаження». Виправлення:
```sh
git -C /opt/configng checkout -- bin/armbian-config   # повернути справжній запускач
```
Ніколи не перезаписуйте `/opt/configng/bin/armbian-config` — обгортці місце лише в
`/usr/local/bin/armbian-config`.

## Практичне
* **Лише один USB-порт?** Тоді UART і `rkdeveloptool` одночасно не потримаєш. Перевіряйте так:
  прошили в eMMC, перемкнули кабель на UART і дивитесь лог звичайного перезавантаження — а не
  через `db` із живим переглядом.
