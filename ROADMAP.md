# aquaPi Roadmap

Open ideas and plans, grouped by topic. Each entry starts with its
priority: **[HIGH]**, **[MEDIUM]**, **[LOW]**, or **[-]** if not decided
yet. v1.0.0 was released on 2026-12-31; new features go into v1.1 or later,
only bugfixes and small additions into a 1.0.x release.

**High priority at a glance**

- [Board support](#board-support): board labels instead of GPIO numbers
  (candidate main topic for v1.1)
- [Raspberry Pi 5](#raspberry-pi-5) (v1.1)
- [First-time setup and system settings](#first-time-setup-and-system-settings):
  guided setup wizard, Systemverwaltung page

**Contents:** [1. Boards and Raspberry Pi models](#1-boards-and-raspberry-pi-models) ·
[2. Drivers](#2-drivers) ·
[3. Nodes and control logic](#3-nodes-and-control-logic) ·
[4. Alerts and messages](#4-alerts-and-messages) ·
[5. Message bus](#5-message-bus) ·
[6. User interface](#6-user-interface) ·
[7. Installation and operation](#7-installation-and-operation) ·
[8. Code and repository](#8-code-and-repository) ·
[9. Done or dropped](#9-done-or-dropped)

## 1. Boards and Raspberry Pi models

### Board support

**[HIGH]** Proposal 2026-10-10, candidate main topic for v1.1. The most
frequent complaint about Pi aquarium controllers is the hardware setup:
wiring, and then finding the right port. Today the port dropdown shows
"GPIO 17", not the label printed on the board.

Steps (the PCA9685 driver they build on shipped in v1.0):

1. **Board profiles:** one small file per board (e.g.
   `boards/aquapcb-v2.json`, `boards/robotank-deluxe.json`) mapping connector
   labels to aquaPi ports ("Power bar 1 - outlet 3" -> GPIO 17, "LED 2" ->
   PCA9685 channel 9, "Temp 1" -> 1-Wire) plus the OS interfaces the board
   needs. The port dropdown then shows the board's labels; without a profile
   nothing changes.
2. **Installer asks for the board** ("aquaPCB / Robo-Tank Deluxe / Basic /
   Leviathan / own wiring") instead of the three interface questions, and
   switches on exactly what the board needs (1-Wire, I²C, PWM overlay).
3. **One starter template per board** (heater on outlet 1, light on LED 1,
   temperature on sensor 1) with ports pre-selected.

No real-time clock support, neither on aquaPCB nor as a board-profile
feature (decided 2026-10-10), even though Robo-Tank has one.

**aquaPCB** (`~/aquaPCB`, for new users). Its pin map is documented in its
own README, so it can be the first profile without any measuring. Same PCB
in two variants: light = 2 dimmable + 4 on/off outputs, full = 6 dimmable
outputs plus DC/LED ports, power bars, floats and feeder. One profile with
two variants (aquaPCB `8455217`):

```
output  light (no U7)   full
Q1      PWM 0           PWM 0         (GPIO 18, hardware PWM)
Q4      PWM 1           PWM 1         (GPIO 19, hardware PWM)
Q2      GPIO 16 out     PCA9685 #1 CH15 PWM / ... out
Q3      GPIO 26 out     PCA9685 #1 CH14 PWM / ... out
Q5      GPIO 13 out     PCA9685 #1 CH13 PWM / ... out
Q6      GPIO 12 out     PCA9685 #1 CH12 PWM / ... out
```

- Variant detection: a PCA9685 at 0x40 means full, none means light, so the
  installer needs no question for it. An upgraded board must have R69-R72
  removed, otherwise both port sets drive the same outputs. Keep the PWM
  overlay on GPIO 18/19. No code change needed before the profile itself:
  `DriverGPIO` already offers GPIO 12/13/16/26.
- v2 full is planned to be cable-compatible with Robo-Tank v3; the light
  variant is aquaPi-only and not a Robo-Tank replacement.
- v2.1 (future): ID EEPROM (M24C64 on GPIO 0/1, 0x50). aquaPi reads
  `/proc/device-tree/hat/product` and `product_ver` and picks the profile
  without asking. Light vs. full is not stored there (an upgrade would make
  it wrong) - keep using the I²C scan. aquaPi must keep I²C bus 0 free (it
  does today).

**Robo-Tank and Leviathan** (easy migration for reef-pi users). Robo-Tank
is actively selling (robo-tank.ca: Deluxe Complete Kit $209.95, DIY Kit
$129.95, Basic with AC power bar $209.95, isolated pH circuit $54.95).

- Deluxe: 2x DB9 power bar ports with 8 I/O each (16 outlets), 7 DC + 7 LED
  PWM outputs from a PCA9685, 2x DS18B20, 1 I²C expansion port,
  battery-backed RTC. Equipment Extension adds 6 DC + 8 aux 0-5/0-10 V ports.
- Leviathan: 12 GPIO outlets, 4 light + 4 dosing PWM outputs, external pH
  over I²C. No pinout on the product page - get it from the manual or by
  measuring a board, never guess.
- Robo-Tank **v3** (the current kit; v2 was only ~10 boards) is documented in
  "Controller and its ports" (Dec 2021,
  docs.google.com/document/d/157epGpa7GK-iZFIC10BRj8FDyrZ1RZr1):

  ```
  DC ports   RJ45  pin 1 GND, pins 2..8 = PCA9685 ch 9,6,7,4,3,2,1 (0-5 V PWM)
  LED ports  RJ45  pin 1 GND, pins 2..8 = PCA9685 ch 15,14,13,12,11,10,8
  sensors    RJ45  pin 1 GND, pins 2..7 = GPIO 23,27,18,17,15,14, pin 8 +5 V
  power bars DB9   wired straight to GPIO
  temperature      GPIO 4 and 22
  feeder           PCA9685 ch 0
  ```
- What the profile has to set: no hardware PWM (GPIO 18 is a sensor input
  there), a second 1-Wire bus (`dtoverlay=w1-gpio,gpiopin=22`), serial
  console off (sensors on GPIO 14/15).

### Raspberry Pi 5

**[HIGH]** v1.1; the v1.0 docs say "not fully supported yet" (decision
2026-11-18). The Pi 5's GPIOs sit on the RP1 I/O chip, which RPi.GPIO 0.7.1
(latest) can't drive.

- DriverGPIO: `GPIO.setup()` fails there, so GPIO in/out ports don't load
  (reported at startup, not silent). Switch to lgpio / `rpi-lgpio` (drop-in)
  or Adafruit Blinka's `digitalio` (already a dependency for I²C) - lgpio
  also works on older Pis.
- DriverPWM: finds PWM pins via `RPi.GPIO.gpio_function()` (fails on the
  Pi 5, caught - no PWM ports) and hardcodes `/sys/class/pwm/pwmchip0`; the
  Pi 5's PWM is on RP1 with another chip number. `install.sh`'s
  `dtoverlay=pwm-2chan` likely needs a Pi 5 variant too.
- Expected fine (unverified): 1-Wire (w1-gpio + device-tree pin detection),
  I²C via Blinka (ADS1115, PCA9685), TC420, Shelly, text.
- Needs a real Pi 5 to test; then put it back in the docs' list.

## 2. Drivers

Existing: GPIO, on-board PWM, DS1820, ADS1115, PCA9685, TC420, Shelly
relay/dimmer/switch input, Email/Telegram, eISCP (experimental).

A new driver alone is enough for a plain scalar sensor (`Ain`/`Bin`) or
actuator (`Aout`/`Bout`): ORP probe (mV), float/leak switch, heater on a
relay, single-colour LED, air pump / powerhead / UV / skimmer on-off, single
PWM fan. Everything else needs a specialized chain, see
[Chains that need more than a driver](#chains-that-need-more-than-a-driver).

### Shelly inputs

**[MEDIUM]** Finish the remaining input types together. Inputs in switch
mode work since 2026-10-10.

- **Momentary push buttons:** an event, not a level, so they don't fit the
  level-oriented bus. Needs a toggle/latch node, or a driver that turns each
  press into a short pulse.
- **Temperature add-on, also on a remote site:** devices behind a VPN are not
  found via mDNS, so this needs static IPs in the configuration plus an `Ain`
  driver for the add-on's sensors. Check the device's live `/status` answer
  first, then write the parsing in `_identify()`.

### Drivers for our own projects

**[MEDIUM]**

- DC motor on an H-bridge, for the DIY doser whose pump motor runs through
  an H-bridge on two GPIOs (placeholder `DriverMotor`, "H-Bridge 1", in
  `aquaPi/driver/__init__.py`)
- Generic file-based input and output, shell-script output

### Common hardware without a driver

**[-]** Analysis 2026-09-10.

- **Integrations:** an MQTT bridge is the highest-leverage single addition
  (Tasmota / Zigbee2MQTT / ESPHome; one bridge exposes many entities).
  Home Assistant REST / Kasa / Tuya for plugs beyond Shelly. Modbus RTU/TCP
  (pro chillers, dosers, controllers). These are whole protocols rather than
  a port; network audio already has the experimental eISCP path.
- **Sensors:** other I²C ADCs (ADS1015, MCP3421, PCF8591); EZO / I²C smart
  probes (pH, EC, DO, ORP, RTD - no software calibration needed); air
  temperature/humidity (BME280, SHT31, AHT20, DHT22); RTD/thermocouple
  (MAX31865, MAX31855 - heater-element temperature); water level (ultrasonic
  JSN-SR04T, eTape, capacitive, optical IR); pulse flow meter (needs a
  counter input); light/PAR/lux (BH1750, TSL2591); current/power (INA219,
  INA226 - pump/heater failure detection).
- **Actuators:** GPIO/relay expanders (MCP23017, I²C 8-relay boards); MCP4725
  DAC for true 0-10 V/0-5 V control (pro ballasts, chillers, DC return
  pumps); motor/stepper/servo drivers (A4988, DRV8825, TB6612 - dosers,
  feeders, valves); DMX/Art-Net; IR blaster (IR-only chillers/AC).

### Interrupt-driven inputs

**[LOW]** Instead of polling (`in_nodes.py`): a driver/architecture-level
change, likely hardware-dependent.

## 3. Nodes and control logic

### New and extended nodes

- **[MEDIUM] Delay controller**, a flexible one, so a chain can run steps one
  after the other. First use case: dosing from a stirred reservoir - run the
  stirrer, let the reservoir settle, then dose (what Robo-Tank's web app
  offers as "dosing pump stirrer"); with the delay node this needs no
  dosing-specific node. Not designed yet.
- **[MEDIUM] `ScheduleInput`: optional end time**, for repeated short pulses
  within a part of the day, e.g. a wave maker every 2 min for 10 s, from
  14:00 to 19:30. Empty = no end, as today. To decide and test: an end time
  before the start time (past midnight) and which weekday that part belongs
  to, DST changes. Possible today with two schedules and a `MinAux` (= AND).
- **[MEDIUM] Analog or random-value schedule input** (today's
  `ScheduleInput` is binary-only).
- **[MEDIUM] Cloud telemetry node.**
- **[-] Aging check for pH probes** during calibration: JBL's guidance is to
  reject a probe if the pH7/pH4 offset exceeds ~40 mV or the voltage
  difference drops below ~90 mV.

### Water flow monitoring

- **[MEDIUM] `VolatilityAux`** (standard deviation of a source's last N
  readings; reduced water flow shows as increased temperature volatility) is
  EXPERIMENTAL since 2026-10-10 and needs further research: the findings
  predate the PID retune (180/0.05, sensor 60 s/avg 3) and may no longer
  hold. It is listed in `db.EXPERIMENTAL_NODE_TYPES`, so new nodes need
  `"EXPERIMENTAL_NODES": true` in config.json; existing ones keep working.
- **[MEDIUM] Alert on blocked flow**, not designed yet. Three live filter-off
  runs on the real tank (2026-09-19, 2x 2026-09-22) validated the signal:
  - Recommended base: a threshold that must be exceeded for some *duration*.
    That covers both known false alarms without an ambient-temperature
    sensor: sensor/PID noise (a real 8 h baseline never exceeded ~8.3 %,
    always in short blips) and water changes (self-correcting).
  - Open: the `samples` window changes the peak value (30 samples ~37 %, 10
    samples ~24 % for a comparable event); the signal can go quiet mid-event
    if the temperature briefly plateaus while the heater still winds up; the
    margin against real water changes is not measured yet.
  - A slowly clogging filter is a different failure shape and may need a
    separate long-term trend check.

### Chains that need more than a driver

**[-]** Analysis 2026-09-10. The bus carries one scalar per node (bool as
100/0, analog float, or text) and a chain is
`input(s) -> aux -> controller -> device`.

- **Interlock / anti-short-cycle:** chiller/compressor (min-on and min-off
  time; `ThresholdCtrl` is pure hysteresis today), redundant ATO (dual float
  + fill timeout + reservoir low, hard stop on any fault - overlaps the
  `AlertLongActive` idea), heater over-temperature cutoff (independent high
  limit overriding the PID in the output path), CO2 with night shutoff (pH
  control *gated* by the light schedule - needs a boolean-gate aux node).
- **Pulse / count / duration instead of a level:** flow meters (pulse output;
  `PortFunc` has no counter type), dosing pumps / auto-feeders / actuated
  valves / steppers (one-shot action node: "run N ml / N s / N steps"),
  dosing to a target (meter volume until a setpoint is reached, with
  lockout), push buttons (see [Shelly inputs](#shelly-inputs)).
- **Several channels per port:** RGB/RGBW/multi-emitter LED fixtures (see
  [RGB light](#5-message-bus)), DMX/Art-Net lighting (512 channels per
  universe, needs channel grouping like an oversized TC420).
- **A value has to be fed into the driver:** an EZO pH probe needs the water
  temperature per read; EC/conductivity/TDS probes need temperature
  compensation and a cell constant; dissolved oxygen needs temperature and
  salinity/pressure. There is no sensor->driver channel today.
  - Possible design (Markus, 2026-09-10) without a new message type: one
    hybrid node with `ROLE = AUX | IN_ENDP` (`BusRole` is a `Flag`). It
    receives the temperature the AUX way, writes it to the device, reads the
    compensated value and posts it as an input. EC: same with one received
    input; DO: two (temperature + salinity).
  - With two port drivers (`Aout` + `Ain`) for one device, both must resolve
    to the same address, which the UI cannot enforce, and
    `PortDriverMixin`/`get_settings` assume one `port` per node. Cleaner: a
    bidirectional port type (e.g. `PortFunc.Aio`), one `IoPort` whose driver
    can write and read. `DriverGPIO` already inherits both `OutDriver` and
    `InDriver`, it just registers in/out as two ports.

### Less common feature ideas

**[LOW]** Not designed yet.

- Over-temperature dims the light or spins up a fan, e.g.
  `min(LightCtrl, clipped_inverse_scaled_temperature) -> AnalogOut`.
- Low pH turns on the light, to let plants consume more CO2.
- Sizing heuristics for heater/CO2-valve capacity based on observed
  utilization.

## 4. Alerts and messages

- **[MEDIUM] More `AlertCond` types:** warn if a controller cycles too fast
  or is stuck on/off too long. Commented-out stubs in `alert_nodes.py`
  (`AlertLongActive`/`AlertLongInactive`, `now - _last_off/_last_on >
  limit`). A backend-only change: add the class to `ALERT_COND_FACTORY` (the
  dropdown follows it); a class for another data range (e.g. BINARY only)
  also needs `node_filter_by_class` on the `node_id` sub-field.
- **[MEDIUM] Show the causing node** on a triggered alert's widget ("reverse
  chip"); blocked on no directed bus messaging today.
- **[MEDIUM] Node that sends predefined messages** when triggered, for
  reminders, statistics and similar notifications that aren't alerts.

## 5. Message bus

- **[MEDIUM] Split bus:** a headless sub-bus on another system, coupled
  through bridge nodes; or two full aquaPi systems sharing some or all of
  their bus traffic. Concrete use case (2026-12-29): a small sensor-only Pi
  (a 32-bit Zero W is enough) reads a group of DS18B20, the main instance
  uses them like its own sensors - replaces an ageing pilight/OpenHAB setup.
  Needs:
  - bridging a group of nodes at once, not one bridge node per sensor
  - a lost connection counts as a missing sensor (`MsgFault`): alert, and
    outputs depending on it switch off
- **[MEDIUM] Macros/scenes:** a scheduled or triggered sender of messages,
  possibly needing affected nodes to suspend their own listening to avoid
  conflicts (a "MsgControl" with suspend/overrule/resume?). Still just
  discussion.
- **[MEDIUM] Sub-data:** nodes posting more than one datum, and listeners
  picking one of them. RGB light is the concrete case.
- **[MEDIUM] RGB light** (builds on sub-data), e.g. a sibling of
  `DriverShellyDimmer` for the `/color/N` endpoint. Needs a TUPLE-like
  MsgData range for (r, g, b) and a color controller node (HSV cycling,
  presets, ...). Then either three dimmer nodes each listen to their own
  R/G/B sub-datum, or one new DeviceNode takes the tuple and combines three
  dimmer channels.

## 6. User interface

- **[MEDIUM] `/log` page** to view logs, warnings and configured events.
- **[LOW] Profil page** (per-user preferences: language, theme): name agreed,
  deliberately not built while it's only 2 settings.
- **[LOW] Translate the backend:** `api.py` error messages and the
  dashboard's "Read error!" are English only. Old note: use Python's
  `gettext`.

## 7. Installation and operation

### First-time setup and system settings

- **[HIGH] Guided setup wizard** on top of the Wiring editor's templates and
  snapshots: the UI-driven counterpart to `./manage` and `install.sh`.
- **[HIGH] Systemverwaltung page** (system-wide settings; name agreed).
  Remaining scope: driver accounts and blacklist, today edited by hand in
  `config.json`; optionally a web editor for the Email/Telegram data that
  `./manage reconfig` covers in the shell.
- **[LOW] `./manage reset-password`:** set a new password for a user (default
  `admin`) over SSH, for installations without a working email account - the
  only way out there today is a Python one-liner with
  `db.set_user_password()`, or removing `instance/users.sqlite`, which also
  drops all users, dashboards and the email/Telegram setup. Prompt twice,
  clear the login lockout, bilingual like `init-admin`, describe it in both
  `INSTALLATION` guides. Small; possibly in a later 1.0.x.
- **[-] Configure the app with a JSON option** on the command line, for
  scripted initial setup.

### Installer and system

- **[MEDIUM at most] Ready-to-flash image** next to `install.sh`, e.g. v1.1.
  reef-pi has an install script for a complete Trixie 64-bit system:
  https://www.reef2reef.com/threads/reefpi-update-raspberry-pi-os-trixie-64bit.1142965/
  Assessment 2026-12-29:
  - No image per Pi model needed. One 64-bit Bookworm image covers Zero 2 W,
    3 and 4 (5 with the known limits). A 32-bit image would run everywhere,
    but without QuestDB - so Zero W users stay with `install.sh`.
  - Build: a script customizes the official Bookworm Lite image (chroot/
    QEMU), possibly in GitHub Actions on the release tag.
  - Main work: split `install.sh` into build time and first boot.
    - Admin password, `secret_key` and SSH host keys must be created on
      first boot, never be part of the image.
    - The user only exists after first boot: fixed location (e.g.
      `/opt/aquaPI`) with its own service user; updates must handle that.
    - No prompts: 1-Wire, I²C and PWM always on; the WiFi watchdog must
      not depend on WiFi being active at install time.
    - To check: does the current Raspberry Pi Imager still offer WiFi/SSH
      presets for third-party images?
  - First step: setup via SSH. Later: first-time setup in the browser
    (admin password), so no terminal is needed at all.
  - Ongoing cost: new image plus a hardware test per release, and the
    bundled OS ages (security updates).
- **[-] Raspberry Pi OS Trixie:** needs at least the OpenJDK 17 -> 21 change
  in `init`; not tested.
- **[-] Cosmetic installer leftovers** from the v1.0 test: an update shows the
  hardware heading without questions, stopping QuestDB for it logs a failure,
  and the "do not work since startup" message is English only.
- **[LOW] Memory relief for small headless Pis.** Measured on a Pi Zero 2 W
  (416 MB RAM visible) on 2026-12-29: 246 MB swapped out, mostly cold QuestDB
  Java pages, 161 MB RAM still available. The SD card gets ~1.3-1.4 GB/day of
  writes (~30 full writes of a 16 GB card per year): uncritical; swap is only
  about a quarter of that. Candidates as optional `install.sh` steps, **only
  after extensive testing on the user's own Pi**:
  1. zram instead of swap on the SD card (Bookworm: remove `dphys-swapfile`,
     install `zram-tools`, ~50 % of RAM, lz4): faster, fewer writes, little
     CPU at this swap rate. Can be switched without reboot.
  2. Shrink the graphics reservation: `config.txt` has
     `dtoverlay=vc4-kms-v3d` with a 256 MB CMA reserve plus `gpu=64M`, and
     camera/display auto-detect on - a headless Pi needs almost none of it
     (e.g. `dtoverlay=vc4-kms-v3d,cma-64`, `gpu_mem=16`, auto-detect off).
     Needs a reboot: only with someone on site able to power-cycle, since a
     warm reboot once hung a Zero 2 W for days.
- **[LOW] Structured systemd journal logging** via a Python logging handler
  (https://trstringer.com/systemd-logging-in-python/). Plain output already
  lands in `journalctl -u aquapi`.

## 8. Code and repository

- **[MEDIUM] `tc420` from PyPI** instead of the git submodule (possible now
  that v1.0 is out). The fork is published there since 2026-12-22 (0.5, same
  package name). Removes the submodule, the `sys.path` hack in
  `DriverTC420.py` and the special case in `release.yml`; `install.sh` needs
  its own copy of the udev rule.
- **[MEDIUM] `click`-based options for `./run`/`./dbg`** (e.g.
  `--resetfactory`, `--list`) instead of today's plain flags; `./manage`
  already works that way.
- **[MEDIUM] `__reduce__` instead of `__getstate__`/`__setstate__`**, except
  where a class starts threads on restore. Every new node type has used the
  old pair since, so this would now touch a lot of code.
- **[LOW] Shrink the git history:** two old QuestDB tarballs
  (`questdb-7.1.3-*.tar.gz`) are still in it. Rewriting history
  (`git filter-repo`/BFG) is destructive for a shared repo - needs an
  explicit, separate, approved pass.

## 9. Done or dropped

Short reminders only; the details are in the git history.

- **v1.0.0** (2026-12-31): PCA9685 driver, bilingual installer and guides,
  `./manage` (backup, restore, reconfig, systemd service), WiFi watchdog,
  missing-sensor fail-safe. Tested on a Pi 3B (64-bit) and a Zero W (32-bit).
  Not tried on real hardware, only in simulated tests: PCA9685 dimming at 1 %
  and the PWM/out exclusivity of one channel.
- **Pi Zero 2 W loses WiFi after some days** (the old ToDo entry): the
  failures followed access point switches. Handled by the WiFi watchdog
  (driver reload; its reboot stage is off by default, a warm reboot once hung
  the Pi) and by pinning the access point, see README.
- **2026-09:** 2-point calibration for `ScaleAux`; type check for wiring
  connections; alert conditions as an ordinary record-list setting; shared
  `apiRequest.js` for all stores; templates/snapshots as drafts; `SunCtrl`/
  `FadeCtrl` thread race; routing without `#`; one-shot migration code
  removed.
- **Dropped:** real-time clock support (DS3231), decided 2026-10-10.

<!-- add new ideas to the matching chapter, with a priority -->
