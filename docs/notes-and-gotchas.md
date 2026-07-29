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
  vendor miniloader can't load a `u-boot.itb`, and you get a black brick (recoverable only
  via Maskrom). To change DDR, edit the existing idbloader in place (see main README §6).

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

Здобуті кровʼю деталі, що коштували нам годин — можливо, зекономлять твої.

## Інструменти (macOS)
* **Збери `rkdeveloptool` з 2 правками:** у `main.cpp` `int nSectorSize` →
  `const int nSectorSize` (2 місця, VLA `-Werror`); у `RKComm.h` `#define CMD_TIMEOUT 20000`
  (за замовчуванням `0` = вічне зависання на невдалому трансфері).
* **Трюк із таймінгом USB для Maskrom:** libusb на Apple Silicon не передає керуючий трансфер
  Maskrom, поки USB не перепідключити **після** входу плати в Maskrom. Якщо `db` каже
  `Downloading bootloader failed!` — перепідключи й повтори. USB2-хаб допомагає.
* **`rkdeveloptool pack` читає `./config.ini`** з поточної теки (аргумент-шлях ігнорує). У
  rkbin `RK3328MINIALL.ini` індекси `LOADER1/LOADER2` зсунуті для pack → переномеруй у
  `LOADER0/LOADER1`.
* **`boot_merger` — це x86-64 Linux-бінарник** — не запуститься ні на macOS, ні на arm64-боксі.
  Використовуй `rkdeveloptool pack`.

## Завантаження та прошивка
* **Замикай CLK eMMC лише *на мить*.** Постійне заземлення робить eMMC невидимим, і ламається
  все, що має *писати* eMMC (інсталятор, `wl`).
* **SD-бут працює, але стоковий завантажувач на eMMC його перехоплює** — вендорний U-Boot
  2017.09 стартує й пробує Android-флоу на твоїй Armbian-SD, тоді падає. Лік: занулити сектор 64
  eMMC або CLK-short.
* **Ця інсталяція — MAINLINE U-Boot** (idbloader TPL+SPL @ сектор 64 → `u-boot.itb` FIT @ 16384
  → trust @ 24576). **Не роби `rkdeveloptool ul` вендорного RKFW-лоадера поверх** — вендорний
  miniloader не вміє вантажити `u-boot.itb` → чорна цегла (відновлення лише через Maskrom).

## Розгін DDR — пастки
* **Частота — 6× little-endian uint16 = МГц** усередині DDR-TPL блоба (`333=4D01`, `666=9A02`,
  `800=2003`). У нашому робочому idbloader поле на `0x4c48`.
* **Генеричний rkbin `rk3328_ddr_v1.22` не тренується вище 333** тут (`… 0xFFFFFFFF … ERR`).
  Рідний блоб плати **v1.16** тренується чисто на 666/800.
* **`ddrbin_tool.py` НЕ вміє міняти частоту DDR на RK3328** (у його таблиці freq = `X`). 2T уже
  ввімкнено; тюнінг vref/eye-scan для RK3328 не підтримується. Софтового важеля «врятувати»
  погану частоту немає — бери правильний блоб.
* **Пастка `db`-тесту:** можна зібрати RKFW-лоадер із external-TPL блобом (v1.15/v1.16) як
  `CODE471` і `db`-нути для *перевірки* тренування. DDR **натренується** (UART друкує `OUT`), але
  вендорний `usbplug` (`CODE472`) не приймає передачу від цих блобів, тож `rl`/`wl` потім
  **падають** — виглядає як провал частоти, хоча це не так. **Суди про тренування за UART
  `OUT`/`ERR`, а не за `rl`.** (Рідний блоб MiniLoaderAll передачу приймає — тому його й беруть
  для реального `wl`.)
* **Смуга виходить на плато після 666 МГц** — вузьке місце стає одноканальний 32-бітний
  контролер + CPU, тож 800 майже нічого не додає над 666.
* `mtest` **не** вкомпільовано в U-Boot Armbian; для патерн-тестів — `mw.l` + `cmp.l`.

## Сага діагностики — повчальна історія 🎭
До того як знайшли RT9045, ми спалили дні на **хибних програмних теоріях**:

1. *«Битий образ Armbian»* — відкинуто: відтворилось на 3 різних образах.
2. *«Погані чіпи RAM»* — відкинуто: U-Boot CRC-тести (6 патернів, 64 МБ) 100 % чисті.
3. *«Слабкий бін кремнію / нестабільний DVFS»* — обмеження частоти CPU *ніби* допомагало.
4. *«Баг глибокого сну CPU»* — `cpuidle.off=1` знижував краші, і ми в це повірили.

Кожне пomʼякшення «трохи працювало» — бо всі вони **знижували навантаження, нагрів і переходи
станів**, що опосередковано полегшувало маргінальну **термінацію** DDR. Це лікування симптому.
Справжня причина — вмираючий **VTT-регулятор RT9045** (README §5), і вона враз пояснила все:
краші у випадкових підсистемах, сміттєві backtrace, `memtester` що проходить свій регіон поки
ядро сипеться поруч, і ~15-хвилинний час до крашу (термозахист регулятора).

> **Урок:** коли корупція памʼяті щоразу в *іншому* місці, а пomʼякшення лише *знижують* (ніколи
> не усувають) її — припини патчити ПЗ і став мультиметр на живлення DRAM та **термінацію
> (VTT ≈ VDDQ/2)**.

## Wi-Fi (AP6330 / BCM4330)
Модуль — **AP6330 = Broadcom BCM4330** (SDIO id `0x4330`). **Працює з коробки** — `armbian-firmware`
уже містить `brcmfmac4330-sdio.bin` і board-NVRAM (симлінк
`brcmfmac4330-sdio.rockchip,rk3318-box.txt → brcmfmac-ap6330-sdio.txt`). `wlan0` піднімається й
сканує; лишається лише підключитися:
```sh
nmcli dev wifi connect "<SSID>" password "<пароль>"   # далі NM авто-підключається при завантаженні
```
Два рядки dmesg — **косметичні**, ігноруй: `no clm_blob available` (трохи обмежений список каналів) і
`brcmf_p2p_create_p2pdev: timeout … err=-5` (падає інтерфейс Wi-Fi-Direct; на звичайний station-режим
не впливає).

## armbian-config «безкінечна загрузка»
`armbian-config` немає в apt для цього franken-Debian (candidate `none` навіть із налаштованим
`apt.armbian.com`), тож його ставили з джерел (`armbian/configng`, збірка `config-assemble.sh -p`).
configng шукає свої lib відносно `$0`, тож лаунчер має запускатися зі свого справжнього шляху —
клади маленьку `exec`-обгортку в **`/usr/local/bin/armbian-config`**.

Пастка, у яку ми втрапили: вміст обгортки (`exec /opt/configng/bin/armbian-config`) потрапив у
**сам `/opt/configng/bin/armbian-config`** — тобто справжній лаунчер почав exec-ати *сам себе* →
нескінченний цикл, який виглядає як вічне «loading». Лік:
```sh
git -C /opt/configng checkout -- bin/armbian-config   # відновити справжній лаунчер
```
Ніколи не перезаписуй `/opt/configng/bin/armbian-config`; обгортка — лише `/usr/local/bin/armbian-config`.

## Практичне
* **Один USB-порт?** UART і `rkdeveloptool` одночасно не тримати. Тестуй прошивкою на eMMC і
  читанням UART при звичайному ребуті, а не `db` + живий перегляд.
