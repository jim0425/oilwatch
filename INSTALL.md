# OilWatch — Install & Setup (for pilots)

OilWatch keeps an eye on your aircraft's 50-hour oil change. It reads your
ForeFlight logbook, adds up the time you've flown since your last oil change, and
tells you when you're getting close — by a Windows pop-up and/or email, on the
schedule you pick. It runs on **your** PC; your ForeFlight and email passwords are
stored only on your machine (Windows Credential Manager) and are never sent anywhere.

## Install
1. Download **OilWatch-Setup.exe** and run it.
2. If Windows shows a blue "Windows protected your PC" box (because the app isn't
   code-signed), click **More info → Run anyway**. (You can ask us about a signed
   build.)
3. Pick a desktop shortcut / start-at-login if you like, and finish.

## First-time setup (about 2 minutes)
OilWatch opens a 4-step wizard:

1. **Where to get your logbook**
   - *Log into ForeFlight for me* (recommended): enter your ForeFlight username
     (email) and password. OilWatch uses them **read-only** to export your logbook —
     it never files, pays, or changes anything in ForeFlight. They're stored only on
     this PC.
   - *I'll provide my logbook CSV* (no password): in ForeFlight go to
     **Logbook → Export → Export**, save the CSV, and point OilWatch at it.
2. **Aircraft & oil**: pick your tail (auto-filled from your logbook), your last
   oil-change date, and the interval (default 50 hours).
3. **How to notify you**: Windows pop-up (on by default, no setup) and/or email. For
   email, pick your provider (Gmail / Outlook / Yahoo), enter your address and an
   **app password** (there's a "how to get one" link), and hit **Send test email**.
4. **Schedule**: weekly on a day you choose, or every N days, at a time you set.

That's it. OilWatch checks on schedule and notifies you. The main window shows your
current status and the flights it counted so you can sanity-check it against your
logbook. Use **Check Now** any time, and **Log Oil Change…** to reset the counter
after an oil change.

## Notes
- **First ForeFlight login** may take a minute the first time while OilWatch sets up
  its private browser engine (one-time, needs internet).
- **Change your ForeFlight or email password?** Open **Settings…** and update it.
- **Uninstall** from Windows "Add or remove programs." It removes the app and the
  schedule, and asks whether to also delete your saved settings and passwords.
