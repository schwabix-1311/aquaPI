# aquaPi Roadmap

Idea collection, now roughly prioritized (see **Priority:** on each entry;
unmarked entries are still unprioritized). Includes unfinished items moved
over from the legacy `ToDo` file (verified against the current code first -
several original ToDo entries turned out to already be done and were left
there instead, see its DONE section) plus items already tracked in recent
working notes. Some entries below may overlap/repeat each other - that's
fine, sort/dedupe later.

## Release gate v1.0.0 (tag `v1.0.0` on `release/1.0` only when all are done)

- [x] Build the release bundle locally exactly like `release.yml` and check
  its contents: nothing from `instance/`, `logs/`, `pid_autotune_runs/`,
  `tools/`; the tc420 driver is included; `VERSION` is written. Done
  2026-11-10: found and fixed a release blocker (a fresh install crashed
  without `logs/`, 0c46de0) and dropped an unused 4.7 MB gif.
- [x] Test install on a fresh SD card / spare Pi with clean Raspberry Pi
  OS **Bookworm 64-bit** (the documented base; Trixie needs at least the
  OpenJDK 17 -> 21 change in `init`), running `install.sh` against the
  local bundle: QuestDB setup and config, service unit, German prompts,
  `./manage reconfig`. Then run `install.sh` a second time and choose
  "Aktualisieren": configuration, users and backups must survive.
  Done 2026-12-30 on a Pi 3B (32-bit on a Zero W the day before), incl.
  missing sensor and power cut. Found and fixed: QuestDB open to the LAN,
  1-Wire pin offered as output, pulled sensor read as 0 °C, history stuck
  after a power cut. Left, cosmetic: an update shows the hardware heading
  without questions, stopping QuestDB for it logs a failure, and the
  "do not work since startup" message is English only.
- [x] First admin password: a fresh install only logs it (journalctl
  under systemd); `install.sh` and `INSTALLATION.de.md` must show it or
  say where to find it. Done: `./manage init-admin`, shown at the end of
  `install.sh` (a7d7974).
- [x] Decide on RoboTank / Leviathan: decided 2026-11-17 to ship the
  PCA9685 driver in v1.0 (cherry-picked to `release/1.0`, 89ed047) plus a
  README section "Switching from Robo-Tank / Leviathan" with the v3 port
  mapping and the manual OS settings (no hardware PWM, second 1-Wire bus
  on GPIO 22, serial console off). Board profiles stay a v1.1 topic.
- [x] PCA9685 driver tested on a real breakout: done 2026-12-30 on a Pi 3B,
  LEDs on two channels, chip registers read back. Dimmer at 16/25/40 %,
  switch on, off after deleting the node, service restart, cold start.
  Not tried on hardware: 1 % dimming, PWM/out exclusivity of a channel
  (covered by the simulated tests only).
- [x] README in both languages: `README.md` (English) plus a German
  version, linked to each other; `INSTALLATION` in both languages too.
  Done 2026-11-18: `README.de.md` and `INSTALLATION.md`, each pair
  linked. The German README translates the release README; the
  developer sections on `dev_m` stay English-only.
- [x] `install.sh` bilingual (English/German), language taken from
  `$LANG` with a way to override; this includes the prompts of
  `./manage reconfig` and `./manage init-admin`. Done 2026-11-18: asks
  first with `$LANG` as default (Raspberry Pi OS ships en_GB, SSH often
  drops `$LANG`), `--lang de|en`/`AQUAPI_LANG` skip the question, the
  choice is saved in `instance/language` for later `./manage` runs.
- [x] Docs check: README, `INSTALLATION.de.md`, `./manage --help`
  against what the installer really does. Done 2026-11-17 (217b854 and
  follow-up): update mode in `install.sh` (a rerun no longer deletes
  `instance/`), Bookworm 64-bit as tested base with Zero W / 32-bit as
  absolute minimum, list of system changes, update section.
- [x] WiFi watchdog: the driver-reload stage is proven in the field (real
  chip hangs fixed on 2026-10-21 and 2026-10-24). The reboot stage fired
  for real on 2026-11-07 and the warm reboot of the Pi Zero 2 W hung for
  2.5 days (pump and heater off) - it is now off by default
  (`ALLOW_REBOOT=1` to enable), no further test needed.
- [x] Remove the "Release 1.0 is coming soon" note from README.md on main
  (Installation section) - in the same push as the tag.
- [x] CI green on the commit to tag; after tagging, check the GitHub
  release page and download `install.sh` from there once.
- [x] After release: /About on a release install shows `v1.0.0`. Done
  2026-12-31 on the Pi 3B, updated with `install.sh` from the release page.

## Carried over from recent working notes

- `ScaleAux` calibration/adjustment UI - DONE, shipped to `main`+`aquapi2`
  2026-09-16 (latest 0053275). 2-point calibration is now the sole
  canonical state (`aux_nodes.py`), with a frontend widget that shows/
  pre-fills the stored calibration, a live-follow "Sensor lesen" toggle,
  history refresh right after applying, and a reminder to restore the
  read interval afterward. JBL's aging-probe guidance (reject a probe if
  the pH7/pH4 offset exceeds ~40mV or the voltage diff drops below
  ~90mV) was not built in as an automated check - still a possible
  follow-up if wanted.
- Interrupt-driven IO instead of polling (`in_nodes.py`) - driver/
  architecture-level change, likely hardware-dependent. **Priority: low.**
- Systemverwaltung page (global/system-wide app preferences - driver
  accounts, blacklist) - name agreed, page still not built; `config.json`
  hand-edited for now. **Priority: high.** The Email/Telegram config part
  of this idea shipped as `./manage reconfig` instead (see Packaging/
  deployment below, DONE) - a shell-scripted surface rather than a web
  page, per the already-agreed "not a forced web-UI wizard" decision.
  Remaining scope for an eventual web page: driver accounts/blacklist
  only, plus (if still wanted) a non-forced web *editor* for the same
  Email/Telegram data `./manage reconfig` already covers via shell.
- Profil page (personal per-user preferences: language, theme) - name
  agreed, deliberately not built while it's only 2 settings.
  **Priority: low.**
- Backend i18n debt - `api.py` error messages, Dashboard's generic
  "Read error!" alert text still not localized. (Old ToDo note: use
  Python's `gettext` package for this - frontend i18n is already in
  place, this is backend-only.) **Priority: low.**
- Data-type compatibility of `receives` wiring - DONE (feat/wiring-refactor):
  one `data_range`-keyed rule in `components/wiring/wiringConnect.js`
  (`canConnect`/`connectableSources`/`isNumericSource`), used by the
  canvas port dots, the drop check, WiringNodeDialog, NodeReceivesEditor
  and the Alert conditions picker; enforced server-side in
  `db.source_data_range_ok` / `db.check_watched_nodes`
  (`apply_config_diff` + `api_create_node`/`api_update_node` +
  `api_set_node_settings`). A STRING source (Alert, TextInput) can no
  longer be wired anywhere; an AlertCond can only watch a numeric node.
  Remaining: widen `source_data_range_ok` if a finer per-consumer
  contract is ever needed.
- Alert `conditions` as a bespoke concept - DONE (record-list Setting
  type): `Setting` gained `type='record-list'` (value = list[dict] +
  nested `record_schema`), Alert.conditions is one instance of it,
  edited by the generic `SettingRecordList` widget through the normal
  fields/diff/setattr paths. `alertCondEditor.js`, the
  `PUT /api/nodes/<id>/conditions` route, the `updateNodeConditions`
  store action and the WiringNodeDialog Alert forks are gone. A 3rd/4th
  `AlertCond` class is now a pure backend addition (`ALERT_COND_FACTORY`
  + the `class` sub-field's `options`); per-class applicable data_range
  can hang off a future `nodeFilterByClass` schema hint
  (`recordListRows.nodeFilterFor` already reads it).
- The SPA's other Pinia stores (`dashboard`, `settings`, `auth`,
  `users`, `notifications`) now use `store/apiRequest.js` too - DONE.
  `apiRequest()` gained an optional `{form: true}` mode (x-www-form-
  urlencoded body) for `auth`'s plain Flask-Login routes (`/login`,
  `/reset-password`), which reply with `{result, message}` rather than
  the JSON API's `{error}` shape - those callers still read `res.data`
  themselves instead of `res.error`.
- Alert "reverse chip" idea - show the causing node on a triggered
  AlertCond widget; blocked on no directed bus messaging today.
  **Priority: medium.**
- Remote Shelly + temperature add-on - paused mid-implementation,
  needs a live `/status` check to finish `_identify()` parsing.
  **Priority: medium** - grouped with the other Shelly-input work
  (buttons, see the momentary-push-button entry in the hardware
  coverage section below) as "finish off remaining Shelly input types."
- `SunCtrl`/`FadeCtrl` fader thread "join before start" flake - DONE,
  2026-09-23. Was actually a genuine `MsgBus` concurrency bug, not the
  "environmental" flake first assumed (confirmed via CI history: recurred
  3x on idle GitHub-hosted runners since 2026-08-13, no concurrent load
  involved). `_dispatch_one()`'s default unthreaded dispatch runs on
  whatever thread calls `post()`, including a node's own background
  thread - `SunCtrl`/`FadeCtrl`'s fader thread posting progress updates
  could race the main thread's `load_wiring()` replay cascade inside the
  same node's `listen()`. Fixed with a per-node lock around just the
  join-old/create-new/start-new fader-thread sequence (not a bus-wide
  lock around dispatch - a first attempt at that deadlocked immediately,
  since a listener blocking on `.join()` while holding a lock its own
  background thread needs to post progress is a guaranteed circular
  wait; caught before shipping, see `project_sunctrl_fader_thread_flake`
  memory for the full story).
- Template insert / snapshot restore as *draft* operations - DONE,
  2026-09-23. Both now return a preview instead of persisting:
  `instantiate_template()` builds nodes without `.plugin()`, taking an
  explicit `taken_ids`/`existing_positions` from the frontend's current
  draft (not `bus.nodes`) for collision/overlap avoidance.
  `restore_snapshot_into_bus()` (destructive, `bus.teardown()`-based) is
  gone entirely, replaced by `preview_snapshot_nodes()` - a real finding
  during this work: a node's `__init__`/`__setstate__` claims its port in
  the *live*, global `IoRegistry` immediately (not just at `plugin()`
  time), so a snapshot's real (non-blanked) ports meant even "just
  constructing" a node for preview wasn't side-effect-free; the fix was
  to stop constructing real node objects at all for snapshot preview and
  reshape the stored dicts directly instead. The frontend folds returned
  nodes straight into `state.draft` (same `_tempId` convention
  `draftCreateNode()` already used - `state.draft`/`draftBaseline` no
  longer have a `_new` flag at all, superseded earlier by a pure
  baseline-vs-working diff, `wiringDiff.js`), and no longer calls
  `reinitDraft()` afterward. `draftDirty` no longer blocks Insert/Restore
  (only `saveTemplate()`'s own, differently-reasoned guard remains).
- Macro/scene architecture - a scheduled/triggered sender of messages
  on the bus, possibly needing affected nodes to suspend their own
  listening to avoid conflicts (a "MsgControl" with suspend/overrule/
  resume?) - not fully designed, still just discussion. **Priority:
  medium.**

## Moved from the legacy ToDo file (still unfinished)

- Raspberry Pi Zero 2 W loses WLAN after some days - a known upstream
  issue (https://forums.raspberrypi.com/viewtopic.php?t=357703),
  `sudo iw wlan0 set power_save off` was tried as a workaround.
  **Priority: medium.**
- Consider replacing `__setstate__`/`__getstate__` with `__reduce__`
  (remove per-class `__setstate__` except where a class needs to start
  threads on restore) - never done; the codebase has since leaned
  further into `__getstate__`/`__setstate__` for every new node type
  (most recently `ScheduleInput`), so this would now touch a lot of code.
  **Priority: medium.**
- Logging to the systemd journal (see
  https://trstringer.com/systemd-logging-in-python/) - the specific idea of
  structured journal fields via a custom Python logging handler is still
  not done, but its stated prerequisite (`aquapi2` running as a systemd
  service at all) now is - see Packaging/deployment below (`./manage
  service-unit`); plain stdout/stderr already lands in `journalctl -u
  aquapi` for free once installed, without the custom handler. **Priority:
  low.**
- A `/log` route/page to view logs, warnings, and configured events -
  no such route exists yet. **Priority: medium.**
- Allow (re-)configuring the app via a command-line JSON option, for
  simplified/scripted initial setup - not implemented.
- A guided setup wizard for first-time configuration, built on the
  existing Wiring editor's Templates & Snapshots feature (which already
  covers saving/restoring node-graph presets) - the wizard/guided-flow
  layer on top of it was never built. **Priority: high** - same topic as
  Packaging/deployment below (`--reconfig` etc.): the deployment script
  covers scripted/headless setup, the wizard covers the guided/UI-driven
  version of the same first-time-configuration problem.
- New node types: a delay controller - a flexible one, so a chain can
  run steps one after the other. First use case: dosing from a stirred
  reservoir - run the stirrer, let the reservoir settle, then dose (what
  Robo-Tank's web app offers as "dosing pump stirrer"); with the delay
  node this needs no dosing-specific node. Not designed yet. Also an
  analog or random-value schedule input (today's `ScheduleInput` is
  binary-only); cloud telemetry. **Priority: medium.**
- More input/output drivers: a generic file-based input, a Shelly
  *input* (distinct from the existing Shelly relay/output driver,
  which is already implemented), a PCA9685 PWM driver, a DC-motor
  driver for an H-bridge (required for our own DIY doser, whose pump
  motor runs through an H-bridge on two GPIOs - see the `"H-Bridge 1"`
  `DriverMotor` placeholder in `aquaPi/driver/__init__.py`), a file-based
  output, and a shell-script output driver. **Priority: medium** - the
  Shelly input part is grouped with the other Shelly-input work (see
  Remote Shelly + temperature add-on above).
- Add `click`-based CLI options (e.g. `--resetfactory`, `--list`, ...)
  instead of today's plain env-var/flag-based `./run`/`./dbg` scripts.
  **Priority: medium.**
- Known repo hygiene issue: two old QuestDB tarballs
  (`questdb-7.1.3-no-jre-bin.tar.gz`, `questdb-7.1.3-rt-linux-amd64.tar.gz`)
  are still bloating git *history* (confirmed still present via
  `git rev-list --objects --all`), even though `.gitignore` now
  prevents new ones from being tracked. Rewriting history
  (`git filter-repo`/BFG) would shrink the repo significantly but is
  destructive for a shared repo - needs an explicit, separate,
  approved pass. **Priority: low.**
- Use `tc420` from PyPI instead of the git submodule. The fork is
  published there since 2026-12-22 (0.5, same package name; the PEP 541
  request is resolved). Would remove the submodule, the `sys.path` hack
  in `DriverTC420.py` and the special case in `release.yml`;
  `install.sh` needs its own copy of the udev rule. Not before aquaPi
  v1.0. **Priority: medium.**
- Packaging/deployment - DONE: `./manage` (`aquaPi/cli.py`, a `click`-based
  CLI, invoked via the `./manage` wrapper at the repo root) covers
  `reconfig` (interactive Email/Telegram setup), `backup`, `list-backups`,
  `restore` (new `db.py` functions `list_backups()`/
  `restore_backup_archive()`, none of this existed before - `restore` was
  the one capability with zero prior backend support), and, folded in
  during planning, `service-unit` - generates and (`--install`) installs a
  systemd unit, making `aquapi2` finally runnable as a real service
  (start/stop/restart/enable/auto-restart-on-failure) instead of a `./run`
  process kept alive in a shell. `./run`/`./dbg` are now explicitly
  development-only; `./manage service-unit --install` is the intended
  production path. Not a PyInstaller one-file freeze or a ReefSpy/
  ReefberryPi-style installer - a plain CLI + systemd unit, which covers
  the actual pre-ship need (a real service, backup/restore, first-run
  notification setup) without that extra packaging complexity; revisit if
  a genuinely different distribution model is ever wanted. See also
  Systemverwaltung above (still open - driver accounts/blacklist web page;
  the Email/Telegram config piece it would have covered is now handled by
  `./manage reconfig` instead) and the guided setup wizard above (still
  open, UI-driven version of the same first-time-configuration problem).
- Less common feature ideas, not designed yet (**Priority: low** for
  all of the below):
  - Over-temperature dimming the light or spinning up a fan, e.g.
    `min(LightCtrl, clipped_inverse_scaled_temperature) -> AnalogOut`.
  - Low pH turning on the light, to let plants consume more CO2.
  - Sizing heuristics for heater/CO2-valve capacity based on observed
    utilization.
  - Support for a lux meter.

## New ideas

- **Board support** (proposal 2026-10-10, **Priority: high**, candidate
  main topic for v1.1). The most frequent complaint about Pi aquarium
  controllers is the hardware setup: wiring, and then finding the right
  port. Today the port dropdown shows "GPIO 17", not the label printed on
  the board. Two directions, both wanted:
  - *aquaPi on existing boards* (easy migration for reef-pi users):
    Robo-Tank is actively selling (robo-tank.ca: Deluxe Complete Kit
    $209.95, DIY Kit $129.95, Basic with AC power bar $209.95, isolated
    pH circuit $54.95). Deluxe: 2x DB9 power bar ports with 8 I/O each
    (16 outlets, most likely direct GPIO), 7 DC + 7 LED PWM outputs from a
    16-channel 12-bit PWM controller (a PCA9685 per reef2reef), 2x DS18B20,
    1 I²C expansion port, battery-backed RTC; Equipment Extension adds 6 DC
    + 8 aux 0-5/0-10 V ports. Leviathan: 12 GPIO outlets, 4 light + 4
    dosing PWM outputs, external pH over I²C. No pinouts on the product
    pages - get them from the manufacturers' manuals or by measuring a
    board, never guess.
    Robo-Tank **v3** (the current kit; v2 was only ~10 boards) is documented
    in "Controller and its ports" (Dec 2021,
    docs.google.com/document/d/157epGpa7GK-iZFIC10BRj8FDyrZ1RZr1):
    DC ports RJ45, pin 1 GND, pins 2..8 = PCA9685 ch 9,6,7,4,3,2,1 (0-5 V
    PWM); LED ports RJ45, pin 1 GND, pins 2..8 = PCA9685 ch
    15,14,13,12,11,10,8; sensors RJ45, pin 1 GND, pins 2..7 = GPIO
    23,27,18,17,15,14, pin 8 +5 V; power bars DB9 wired straight to GPIO;
    temperature on GPIO 4 and 22; feeder on PCA9685 ch 0.
    Consequences for aquaPi: GPIO 18 is a sensor input there, so the
    installer's hardware-PWM question (pwm-2chan = GPIO 18/19) must be
    answered "no" on a Robo-Tank - one more reason to ask for the board
    instead; the second temperature port needs a second 1-Wire bus
    (`dtoverlay=w1-gpio,gpiopin=22`); sensors on GPIO 14/15 need the serial
    console off. aquaPCB v2 **(full variant)** is planned to be
    cable-compatible with Robo-Tank v3; the light variant (no PCA9685, no
    DC/LED ports, power bars, floats or feeder) is aquaPi-only and not a
    Robo-Tank replacement.
  - *aquaPCB as an alternative board* (`~/aquaPCB`, for new users): its
    pin map is documented in its own README, so it can be the first board
    profile without any measuring. Same PCB in two variants: light = 2
    dimmable + 4 on/off outputs, full = 6 dimmable outputs plus DC/LED
    ports, power bars, floats and feeder.

  Steps:
  1. PCA9685 driver - DONE on dev_m (`DriverPCA9685.py`, I²C 0x40..0x47):
     every channel as dimmer ("PCA9685 #1 CH0 PWM") and as on/off output
     ("PCA9685 #1 CH0 out"), mutually exclusive. Prerequisite for lights
     and DC pumps on Robo-Tank and Leviathan, and for aquaPCB v2 (DC/LED
     ports, Q2/Q3/Q5/Q6, power bars). Test on a real breakout still open.
  2. Board profiles: one small file per board (e.g. `boards/aquapcb-v2.json`,
     `boards/robotank-deluxe.json`) mapping connector labels to aquaPi ports
     ("Power bar 1 - outlet 3" -> GPIO 17, "LED 2" -> PCA9685 channel 9,
     "Temp 1" -> 1-Wire) plus the OS interfaces the board needs. The port
     dropdown then shows the board's labels; without a profile nothing
     changes.
     aquaPCB v2 needs one profile with two variants (aquaPCB `8455217`):
     ```
     output  light (no U7)   full
     Q1      PWM 0           PWM 0         (GPIO 18, hardware PWM)
     Q4      PWM 1           PWM 1         (GPIO 19, hardware PWM)
     Q2      GPIO 16 out     PCA9685 #1 CH15 PWM / ... out
     Q3      GPIO 26 out     PCA9685 #1 CH14 PWM / ... out
     Q5      GPIO 13 out     PCA9685 #1 CH13 PWM / ... out
     Q6      GPIO 12 out     PCA9685 #1 CH12 PWM / ... out
     ```
     Variant detection: a PCA9685 at 0x40 means full, none means light.
     An upgraded board must have R69-R72 removed, otherwise both port sets
     drive the same outputs. Keep the PWM overlay on GPIO 18/19. No code
     change needed before the profile itself: DriverGPIO already offers
     GPIO 12/13/16/26.
  3. Installer asks for the board ("aquaPCB / Robo-Tank Deluxe / Basic /
     Leviathan / own wiring") instead of the three interface questions,
     and switches on exactly what the board needs (1-Wire, I²C, PWM
     overlay). aquaPCB light vs. full needs no question, see step 2.
  4. One starter template per board (heater on outlet 1, light on LED 1,
     temperature on sensor 1) with ports pre-selected.
  5. aquaPCB v2.1 (future): ID EEPROM (M24C64 on GPIO 0/1, 0x50). aquaPi
     reads `/proc/device-tree/hat/product` and `product_ver` and picks the
     board profile without asking. Light vs. full is not stored there (an
     upgrade would make it wrong) - keep using the I²C scan. aquaPi must
     keep I²C bus 0 free (it does today).

  Decided 2026-10-10: no real-time clock support (neither on aquaPCB nor
  as a board-profile feature), even though Robo-Tank has one.

- Look at how reef-pi installs: a reef2reef thread describes an install.sh
  that sets up a complete Raspberry Pi OS (Trixie, 64-bit) image including
  reef-pi - https://www.reef2reef.com/threads/reefpi-update-raspberry-pi-os-trixie-64bit.1142965/
  Could be interesting for aquaPi's own installer, e.g. a ready-to-flash
  image instead of (or next to) `install.sh` on a fresh Pi OS.

  Assessment 2026-12-29 (proposal: after v1.0, e.g. v1.1):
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

  **Priority: MEDIUM at most.**
- Memory relief for small headless Pis. Measured on aquapi2 (Pi Zero 2 W,
  416 MB RAM visible) on 2026-12-29: 246 MB swapped out, mostly cold
  QuestDB Java pages (2026-11-17: 227 MB), 161 MB RAM still available.
  The SD card gets ~1.3-1.4 GB/day of writes (upper bound, includes an
  aquaPi restart), i.e. ~500 GB/year or ~30 full writes of a 16 GB card:
  uncritical. Swap is only about a quarter of that (~0.3-0.4 GB/day);
  QuestDB itself writes more (~0.6 GB/day). Not needed for v1.0.
  Candidates for a future release, as
  optional `install.sh` steps for headless Pis, **only after extensive
  testing on the user's own Pi**:
  1. zram instead of swap on the SD card (Bookworm: remove
     `dphys-swapfile`, install `zram-tools`, ~50 % of RAM, lz4): swapping
     no longer writes to the SD card (saves at most that quarter) and is
     faster; the compression
     costs little CPU at this swap rate. Can be switched without reboot.
  2. Shrink the graphics reservation: `config.txt` has
     `dtoverlay=vc4-kms-v3d` with a 256 MB CMA reserve plus `gpu=64M`,
     and camera/display auto-detect on - a headless Pi needs almost none
     of it (e.g. `dtoverlay=vc4-kms-v3d,cma-64`, `gpu_mem=16`,
     auto-detect off). Needs a reboot: only with someone on site able
     to power-cycle, since a warm reboot once hung a Zero 2 W for days.
  **Priority: low.**
- Remove all one-shot migration code - DONE (confirmed both had already run
  everywhere they needed to, including `aquapi2`, before removing): `db.py`'s
  `migrate_notification_config_from_json()` (config.json Email/Telegram ->
  users DB) and its call site, and `./dbg`'s ONE-TIME MIGRATION block
  (ScheduleInput cronspec -> frequency/duration/anchor/weekdays). Also
  cleaned up two stale comments elsewhere in `db.py` still referencing an
  even older, already-stripped `./dbg` migration for the long-gone
  `user_notification_prefs` table. Removed the 4 tests that only existed to
  cover the now-gone migration function/integration path.
- Split bus - either a headless sub-bus running on a different
  system/location, coupled through bridge nodes; or two full-blown
  aquaPi systems sharing some or all of their bus traffic.
  Concrete use case (2026-12-29): a small sensor-only Pi (a 32-bit Zero W
  is enough) reads a whole group of DS18B20, the main instance uses them
  like its own sensors - replaces an ageing pilight/OpenHAB setup. Needs:
  - bridging a group of nodes at once, not one bridge node per sensor
  - a lost connection counts as a missing sensor (`MsgFault`): alert, and
    outputs depending on it switch off
  **Priority: medium**, after v1.0.
- `ScheduleInput`: optional end time, for repeated short pulses within a
  part of the day, e.g. a wave maker every 2 min for 10 s, from 14:00 to
  19:30. Empty = no end, as today. To decide and test: an end time before
  the start time (past midnight) and which weekday that part belongs to,
  DST changes. Possible today with two schedules and a `MinAux` (= AND).
  **Priority: medium**, after v1.0.
- More `AlertCond` descendants: warn for hyper/sleepy activity (a
  controller cycling too fast, or stuck on/off too long) - commented-out
  stubs in `alert_nodes.py` (`AlertLongActive`/`AlertLongInactive`,
  `now - _last_off/_last_on > limit`). Now a backend-only change: add the
  class to `ALERT_COND_FACTORY`, add it to the conditions `class`
  sub-field's `options`, and (if it applies to a different data_range,
  e.g. BINARY-only) set `node_filter_by_class` on the `node_id`
  sub-field. The record-list widget + validator pick it up automatically.
  **Priority: medium.**
- `VolatilityAux` (running standard deviation of a source's last N readings,
  flags reduced water flow via increased temperature volatility) -
  EXPERIMENTAL since 2026-10-10: needs further research, the flow-loss
  findings predate the PID retune (180/0.05, sensor 60s/avg3) and may no
  longer hold. Listed in `db.EXPERIMENTAL_NODE_TYPES`, so new nodes of it
  can only be created with config.json's `"EXPERIMENTAL_NODES": true`;
  existing ones keep working. **Priority: medium.** Built and shipped to
  `main`+`aquapi2` 2026-09-18. Sample-count window (not
  time-based - a too-short time window relative to a slow reader could
  never accumulate enough samples, permanently, not just slower; a plain
  count always eventually fills for any source cadence). `scale` output
  multiplier + one-time `auto_scale` calibration (target ≈10, folded into
  the field's own label) so it's visible on the dashboard's dedicated
  0-100 axis instead of squashed flat next to its much-larger-magnitude
  source. Also surfaced and fixed along the way: `apply_config_diff`
  wasn't actually atomic (a late create failure left earlier updates
  committed with no rollback), `load_wiring` never pruned dangling
  references to a node that failed to restore, and every numeric
  Setting field in the app could be blanked into a confusing backend
  error (now reverts client-side instead). JBL's aging-probe automated
  check (see the calibration UI entry above) remains a possible
  follow-up, unrelated to this.
- Actual blocked-flow *alerting* (distinct from the `VolatilityAux` node
  above, which just computes/displays the metric) - not designed yet,
  not started. Three live filter-off runs on the real tank (2026-09-19,
  2x 2026-09-22) validated the signal and produced concrete design
  input: a duration-gated `temperaturheuristik` threshold (not a
  momentary one) is the recommended base, since it resolves both known
  false-positive sources (baseline sensor/PID noise - real 8h baseline
  never exceeded ~8.3%, always in short blips; and deliberate water
  changes - self-correcting, so a sustained-elevation requirement should
  pass them through) without needing an optional ambient-temperature
  sensor. Open items before this could become a real feature: the
  `samples` window size measurably changes the *peak* reported value
  (30-sample window peaked ~37% vs. 10-sample's ~24% for a comparable
  event - a longer window is not simply "smoothed", it can span more of
  a disturbance in one calculation and read higher), stddev alone can
  go quiet mid-event if the water temperature briefly plateaus even
  while the heater is still winding up, and the duration-gate's safety
  margin against real water-change transients is still unmeasured (time
  one to confirm). Also unaddressed: gradual/chronic flow degradation
  (a slowly clogging filter) is a different failure shape than the
  abrupt full-block these runs tested, and may need a separate
  long-window baseline-trend check rather than an event/duration
  threshold. **Priority: medium** - full design discussion + all three
  runs' data preserved in `project_flow_blockage_pid_experiment` memory.
- A node to send predefined messages (distinct from Alerts) when
  triggered - for reminders, statistics, and similar notifications that
  aren't really "alerts". **Priority: medium.**
- Remove hash-based (`/#/`) routing - DONE, 2026-09-23. `vue-router` now
  uses `createWebHistory()`; `aquaPi/pages/spa.py` gained a catch-all
  route (same `spa.spa` endpoint, via Flask's `defaults` trick) serving
  the SPA shell for direct-loaded/refreshed client-side paths like
  `/wiring`, guarded so an unmatched `/api/...` path still 404s instead
  of being swallowed. The emailed password-reset link
  (`auth.confirm_password_reset`) no longer needs to hash-redirect -
  its Flask route already *is* the SPA's target path in history mode.
- Explore how sub-data could be allowed, i.e. nodes posting more than
  one datum on the bus, and listeners to listen to specific sub-data -
  RGB light support (below) is a concrete motivating case for this.
  **Priority: medium.**
- RGB light support (e.g. `DriverShellyDimmer`'s sibling for
  Shelly devices' `/color/N` endpoint, not just brightness-only
  `/light/N`) - would need a new TUPLE-like MsgData range for an
  (r, g, b) triple, plus a TBD color-space controller node to emit
  it (HSV cycling, presets, etc.). Two ways to get from that tuple to
  actual hardware, both riding on the sub-data idea above: either a
  controller emits one RGB tuple and 3 separate AnalogDevice dimmer
  nodes each listen to just their own R/G/B sub-datum, or a single new
  DeviceNode receives the whole tuple and internally combines 3
  dimmer drivers (channels) into one node. **Priority: medium.**

## Hardware coverage: chains and drivers (analysis 2026-09-10)

The bus carries one scalar per node (bool as 100/0, analog float, or
text) and a chain is `input(s) -> aux -> controller -> device`. Picking a
different leaf driver on an existing chain is enough only for a plain
scalar sensor (`->Ain`/`Bin`) or a plain scalar actuator (`<-Aout`/
`Bout`). Fine as-is with just a new driver: ORP probe (mV `->Ain`), float/
leak switch, heater on a relay, single-colour LED, air pump / powerhead /
UV / skimmer on-off, single PWM fan.

### Devices that need a specialized chain, not just another driver

- **A value has to be fed *into* the driver** - there is no sensor->driver
  channel today (see the `ph-control-ezo` note in the pre-ship templates
  work: an EZO-pH needs the water temperature pushed to it per read).
  Same class: EC/conductivity/TDS probes (temp compensation + cell
  constant), dissolved-oxygen probes (temp + salinity/pressure), and
  dose-to-a-target auto-dosing (meter volume until a setpoint is reached,
  with lockout).
  Possible design (Markus, 2026-09-10) that fits the bus without a new
  message type: one hybrid node with `ROLE = AUX | IN_ENDP` (`BusRole` is
  a `Flag`, so combinable). It subscribes to a temperature `AnalogInput`
  the AUX way, and it owns *two* port drivers to the same physical
  device - an `Aout`-type "calibration"/compensation driver it writes the
  received temperature through, and an `Ain`-type driver it then reads the
  compensated pH from - and posts that pH as an IN_ENDP source. Unusual
  (a node holding both an in and an out driver) but needs no core change.
  Generalises: EC = same with one received input; DO = two received
  inputs (temp + salinity).
  Caveat: `PortDriverMixin`/`get_settings` assume one `port` per node, so
  the two-driver form means two port fields in the Wiring editor and two
  port-exclusivity/`shareable` entries, and *both must resolve to the
  same physical device address* - which the UI cannot currently enforce.
  Cleaner solution: a bidirectional port type - one `IoPort` whose driver
  exposes both a write (`Aout`-like) and a read (`Ain`-like) face for a
  single device address (e.g. a new `PortFunc.Aio`; `DriverGPIO` already
  multiply-inherits `OutDriver, InDriver`, it just still registers pin
  in/out as two separate ports). The hybrid node then binds *one* port
  and "write the compensation, read the measurement" happens inside that
  one driver - no matching constraint for the UI to police.
- **Inherently multi-channel** - one "port" isn't one scalar. RGB/RGBW/
  multi-emitter LED fixtures (see the RGB light + sub-data entries above -
  this is the flagship case), and DMX/Art-Net lighting (512 channels per
  universe, needs channel grouping like an oversized TC420).
- **Pulse / count / duration semantics instead of a level** - flow meters
  (pulse output; `PortFunc` has no counter type), dosing pumps / auto-
  feeders / actuated valves / steppers ("run N ml / N s / N steps" one-
  shot action node), momentary push buttons (event vs level - see the
  Shelly-input entry and the parked `project_shelly_button_modes_bus_fit`
  note; needs a toggle/latch node). **Priority: medium** for the Shelly
  button case, grouped with the other Shelly-input work above.
- **Interlock / state machine / anti-short-cycle** - chiller/compressor
  (min-on and min-off time; `ThresholdCtrl` is pure hysteresis today),
  redundant ATO (dual float + fill-timeout + reservoir-low, hard-stop on
  any fault - overlaps the `AlertLongActive` idea), heater over-temp
  safety cutoff (independent high-limit overriding the PID in the output
  path), CO2 with night shutoff (pH control *gated* by the light
  schedule - needs a boolean-gate aux node, none exists).
- **A whole protocol rather than a port** - MQTT (Tasmota / Zigbee2MQTT /
  ESPHome; one bridge exposes many entities), Modbus RTU/TCP (pro
  chillers, dosers, controllers), Home Assistant / Kasa / Tuya plugs.
  Network audio already has the experimental eISCP `TextInput`/`Tout`
  path.

### Missing drivers for common hardware

Existing: GPIO, on-board PWM, DS1820, ADS1115, TC420, Shelly relay/
dimmer, Email/Telegram, eISCP (experimental).

- Sensors: other I2C ADCs (ADS1015, MCP3421, PCF8591); EZO / I2C smart
  probes (pH, EC, DO, ORP, RTD - no software calibration needed); air
  temp/humidity (BME280, SHT31, AHT20, DHT22 - canopy/room); RTD/
  thermocouple (MAX31865, MAX31855 - heater-element temp); water level
  (ultrasonic JSN-SR04T, eTape, capacitive, optical IR); pulse flow
  meter (needs a counter input); light/PAR (BH1750, TSL2591 - overlaps
  the "lux meter" idea above); current/power (INA219, INA226 - pump/
  heater failure detection). (A DS3231 RTC was considered and dropped,
  decision 2026-10-10.)
- Actuators: PCA9685 PWM expander (already listed above); GPIO/relay
  expanders (MCP23017, I2C 8-relay boards); MCP4725 DAC for true 0-10 V/
  0-5 V control (pro ballasts, chillers, DC return pumps); motor/stepper/
  servo drivers (A4988, DRV8825, TB6612 - dosers, feeders, valves);
  DMX/Art-Net; IR blaster (IR-only chillers/AC).
- Integrations: an MQTT bridge is the highest-leverage single addition;
  Home Assistant REST / Kasa / Tuya for plugs beyond Shelly; Modbus.

- **Raspberry Pi 5 support** (**Priority: high**, v1.1; v1.0 docs say
  "not fully supported yet", decision 2026-11-18). The Pi 5's GPIOs sit
  on the RP1 I/O chip, which RPi.GPIO 0.7.1 (latest) can't drive.
  - DriverGPIO: `GPIO.setup()` fails there, so GPIO in/out ports don't
    load (reported at startup, not silent). Switch to lgpio /
    `rpi-lgpio` (drop-in) or Adafruit Blinka's `digitalio` (already a
    dependency for I²C) - lgpio also works on older Pis.
  - DriverPWM: finds PWM pins via `RPi.GPIO.gpio_function()` (fails on
    the Pi 5, caught - no PWM ports) and hardcodes
    `/sys/class/pwm/pwmchip0`; the Pi 5's PWM is on RP1 with another
    chip number. `install.sh`'s `dtoverlay=pwm-2chan` likely needs a
    Pi 5 variant too.
  - Expected fine (unverified): 1-Wire (w1-gpio + device-tree pin
    detection), I²C via Blinka (ADS1115, PCA9685), TC420, Shelly, text.
  - Needs a real Pi 5 to test; then put it back in the docs' list.

<!-- add items below as they come up -->
