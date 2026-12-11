# Using AcademicGuard on computers, tablets and phones

AcademicGuard runs on your institution's server. You use it in a web browser, and you can also **install it
as an app** on most devices, so that it opens from the desktop, dock, taskbar or home screen in its own
window. Installing it is optional: it is the same service either way.

Part A is for teachers and administrators. Part B is for the people who run the server and for anyone who
asks why there is no App Store or Play Store app. Part C lists exactly what was tested.

## A. For teachers and administrators

### What you need

* The address of your institution's AcademicGuard, for example `https://integrity.example.org` (ask your
  administrator), and your account. There is no public sign-up.
* A current web browser: Chrome, Edge, Safari or Firefox.
* A working connection to that server. Uploads, analyses and reports always run on the server, never on
  your device. Without a connection the app shows "You are offline." and a page that explains this.

### Install the app

You can install from the browser's own menu (below), or open **Settings > App on this device** in
AcademicGuard: in Chrome and Edge that panel has an **Install app** button, and in other browsers it shows the
steps for the browser you are using.

| Device and browser | How to install |
|---|---|
| **Windows, macOS, Linux or ChromeOS — Chrome** | Click the install icon at the right end of the address bar, or open the menu (⋮) and choose *Install AcademicGuard…* (in some versions: *Cast, save and share > Install page as app…*). |
| **Windows or macOS — Microsoft Edge** | Click the install icon in the address bar, or open the menu (…) and choose *Apps > Install this site as an app*. |
| **Mac — Safari** (macOS Sonoma or later) | Choose *File > Add to Dock* (or *Share > Add to Dock*). |
| **Windows, macOS, Linux — Firefox** | Firefox on the desktop may not offer to install web apps. Keep AcademicGuard in a tab, or use Chrome, Edge or Safari to install it. |
| **Android — Chrome** | Open the menu (⋮) and choose *Add to Home screen*, then *Install*. |
| **Android — Samsung Internet, Firefox, Edge** | Open the browser menu and choose *Add page to > Home screen* / *Install* / *Add to phone*, depending on the browser. |
| **iPhone and iPad — Safari** | Tap *Share* (the square with an arrow), then *Add to Home Screen*, then *Add*. On recent iOS versions other browsers offer the same item in their Share menu. |

**iPhone and iPad:** the app on the home screen keeps its own sign-in, separate from Safari. Sign in once
more after installing.

If the install option does not appear: the app may already be installed; the address may not start with
`https://` (browsers install only from secure addresses — ask your administrator); or the browser does not
support installation (then keep using it in a tab).

### Updates

There is nothing to update on your device. When the server is updated, an open AcademicGuard window shows
**"A new version of AcademicGuard is available."** with a **Reload** button: finish what you are typing, then
choose Reload. *Later* hides the message until the next check.

### What stays on your device

Only the interface files (scripts, styles, icons), the page that is shown when you are offline, and your
language and theme choice. **Documents, reports and results are never stored on the device for offline use.**
Your sign-in is kept in a secure browser cookie and ends when you sign out. Settings > App on this device
shows the version of the interface and of the server.

### Remove the app

| Where | How |
|---|---|
| Chrome / Edge on a computer | Open the app, then the menu (⋮ or …) > *Uninstall AcademicGuard*; or remove it from `chrome://apps` / `edge://apps`. |
| Mac Dock app from Safari | Remove it from the Dock and delete it from the Applications folder in your home folder (`~/Applications`). |
| Android | Long-press the icon > *Uninstall* (or *Remove*). |
| iPhone / iPad | Long-press the icon > *Remove App* > *Delete from Home Screen*. |

Removing the app does not delete anything from the server.

## B. For server administrators

* **HTTPS is required for installation.** Browsers install web apps and run the service worker only on
  secure origins: `https://` with a trusted certificate, or `http://localhost` on the server itself. The
  institutional profile (Caddy) obtains a certificate automatically for a public host name
  (docs/PRODUCTION_DEPLOYMENT.md). Over plain `http://` to a LAN address the application still works in a
  browser tab, but it cannot be installed and shows no offline page.
* **What the service worker does** (`apps/web/public/sw.js`): it caches only the build's static files under
  `/_next/static/`, the icons and `/offline.html`. It never handles `/api/` requests and never stores pages,
  API responses, documents or reports. Pages always come from the network; when the server cannot be
  reached it shows the offline page. Each build has its own cache, and old caches are deleted on activation.
* **Updates**: the web app compares its build with `GET /version.json` (never cached) every 10 minutes, when
  the window becomes visible and when the connection returns, and then offers *Reload*. Set `AG_BUILD_ID`
  (for example the git commit) when you build the web image, so that two builds of the same version are told
  apart; the release workflow does this.
* **Manifest and icons**: `/manifest.webmanifest` (from `apps/web/app/manifest.ts`), icons in
  `apps/web/public/icons/` and `apps/web/app/` (generated by `scripts/generate_icons.py`, including maskable
  and Apple touch icons). The app name is "AcademicGuard".

### Why there is no App Store, Play Store or desktop installer

The installable web app (PWA) is the supported way to have AcademicGuard as an app. Native packages are not
built, for these reasons:

* AcademicGuard cannot work without the institution's server: a native package would be a window around the
  same web pages, with no offline capability added.
* Distributing native apps requires paid developer accounts and code-signing certificates (Apple Developer
  Program, Google Play developer account, a Windows code-signing certificate), review by the stores, and a
  separate update channel. The project does not incur these costs without the owner's approval.
* **An unsigned iOS or iPadOS package cannot be installed on ordinary iPhones and iPads.** Apple devices
  install apps only from the App Store, from an organisation's managed distribution, or under development
  and test provisioning that is tied to registered devices and expires. No such package is provided, and
  none should be described as installable on any iPhone.
* An unsigned Windows or macOS installer would trigger security warnings (SmartScreen, Gatekeeper) that
  teach users to bypass them.

If the owner later wants store distribution, the PWA can be packaged with standard tools (for example a
Trusted Web Activity for Google Play) after the accounts above exist; that needs separate testing on real
devices before any announcement.

## C. What was tested, and what was not

Tested automatically for version 0.9.0 (commands and outputs in docs/TEST_RESULTS.md §v0.9.0):

| Check | Browser / environment | Result |
|---|---|---|
| Manifest fields, icon sizes (192, 512, maskable, Apple touch 180×180), manifest and Apple meta links | Chromium 158 (Playwright), desktop | passed |
| Chromium reports **no installability problem** for the sign-in page (and does report "no-manifest" for a page without a manifest, as a control) | full Chromium 158, normal profile | passed |
| The service worker stores only `/_next/static/`, `/icons/` and `/offline.html`; never `/api/` | Chromium 158 + unit tests of `sw.js` | passed |
| Offline notice in the app and on the sign-in page; offline page at 1440 px and 390 px width; automatic return when back online | Chromium 158 | passed |
| `/version.json` is never cached; the update notice appears after the web container is replaced by a new build, and *Reload* moves the page and the service worker to the new build | Chromium 158 against the Docker stack | passed (`v0.9.0-pwa-update-flow.txt`) |
| Layout on a phone and a tablet viewport (Pixel 7, iPad Mini) | Chromium with device **emulation** | passed |
| Accessibility rules (axe-core, WCAG 2.2 A/AA) on every page, light and dark | Chromium 158 | passed |

Not tested — these results would need real devices or other browser engines, which were not available:

* Safari (WebKit) on macOS, iPhone or iPad, and Firefox: no automated or manual test was run.
* Real Android, iPhone or iPad devices: the phone and tablet results above are **emulated** viewports in
  Chromium, not real devices, real touch input or real installation.
* The actual install dialogs and home-screen icons of each operating system: only Chromium's own
  installability check was run.
* Microsoft Edge: it uses the same engine as Chrome, but was not tested separately.

The installation steps in part A follow each browser's documented behaviour; please report any difference
you see on your device to your administrator.
