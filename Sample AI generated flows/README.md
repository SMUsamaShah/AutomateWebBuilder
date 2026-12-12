# Sample AI generated flows

These are the current AI-generated Pixel Watch reminder and persistent bedtime
guard flows. Download the `.flo` files using GitHub's raw download, then import
them into LlamaLab Automate on the phone. Stop older copies first.

| Flow | Purpose | Description for Automate |
| --- | --- | --- |
| [Pixel_Watch_Battery_Nag.flo](Pixel_Watch_Battery_Nag.flo) | Watch battery popups at 10% and 5%, without an ongoing watch-status card | [Copy description](Pixel_Watch_Battery_Nag.description.txt) |
| [Bedtime_Guard_Offline.flo](Bedtime_Guard_Offline.flo) | Warn after inactivity, then pause media and lock; stay armed across screen-off | [Copy description](Bedtime_Guard_Offline.description.txt) |

## Add the descriptions in Automate

After importing, open the flow editor's **Properties** and paste the matching
`.description.txt` into **Description**, then save. Downloading a `.flo` file
alone leaves that field blank: Automate stores descriptions separately, and
does not automatically load matching text files.

[Flow descriptions](../docs/FLOW-DESCRIPTIONS.md) documents the storage boundary
and how an Android sharing integration can supply a description during import.
The flow files contain no hard-coded personal watch address or device-local
cross-flow ID.

## Pixel Watch reminders

Enable Automate's **Nearby devices** and **appear atop of other apps** privileges.
Start the flow and pick the watch. It reads Android's cached battery immediately,
then uses Bluetooth battery broadcasts only as signals to refresh that exact
watch's cache entry. Earbud reports cannot replace the selected watch's value.

| Last reported battery | While the phone is interactive and unlocked |
| --- | --- |
| Above 10% | Quiet; no watch-status notification or reminder timer |
| 6–10% | Popup, short vibration and chime every five minutes |
| 0–5% | Urgent popup, triple vibration and chime every minute |

Close a popup with **OK**, or it times out after 20 seconds. Closing it does not
disable future reminders. Display time counts toward the interval. New lower
percentages may prompt immediately; duplicate readings do not restart the timer.
Sound respects notification volume and Do Not Disturb. Automate's own service
notification is independent of the removed watch-status card.

Charging is inferred from a rising percentage, rather than a charger-connected
flag. Alerts can continue briefly until the next higher percentage arrives.
Readings older than two hours expire for reminders. Failed reads are logged and
give a brief toast. No GATT connection, scan, periodic battery polling or network
connection is made.

The file includes a small DEX reader, extracted read-only into Automate's private
cache and run with `app_process` through the ordinary Shell command block under
Automate's own UID. It calls Android's cached Bluetooth API for the picked MAC
address; the process has a 15-second timeout. It does not require a separate APK,
root, ADB connection or running Shizuku service. This internal API was verified
on a Pixel 4a 5G (Android 14) with Pixel Watch 4; other software may differ.

Embedded reader SHA-256:
`7675c53fe294eaaf6828efb97d9bb25c15cdd6f0a05524cfc787a589a634e0d0`.

## Bedtime guard

Grant DUMP once, using a computer:

```sh
adb shell pm grant com.llamalab.automate android.permission.DUMP
```

Or run this from an already configured Shizuku-enabled shell:

```sh
pm grant com.llamalab.automate android.permission.DUMP
```

Also enable Automate's requested **appear atop of other apps** and accessibility
screen-control privileges. The flow needs no running ADB/Shizuku service or
network afterward. It reads this phone-local marker:

```sh
dumpsys power | grep -F -e 'mLastUserActivityTime(excludingAttention)=' -e 'Permission Denial'
```

| Start mode | Inactivity before warning | Response time | Check interval |
| --- | --- | --- | --- |
| Start bedtime guard | Five minutes | 20 seconds | 10 seconds |
| Test guard | 30 seconds | 15 seconds | Five seconds |

Try **Test guard** first. Leave a video playing without touching the phone.
**Keep watching** resets the timer; an unanswered **Still watching?** dialog
pauses media if possible, then attempts to lock the screen. **Stop guard** or
dismissing the warning before timeout stops the whole controller.

Screen-off stops only the active monitoring child. The controller stays running,
waits for screen-on and unlock events, then starts a fresh inactivity period.
It has no nightly schedule and monitors daytime use while armed too. Stop it in
Automate when monitoring is not wanted.

This detects a lack of input, not sleep. Passive reading or watching can trigger
the warning. Phone movement and breathing do not reset the activity marker.
Allow an extra check interval plus Android scheduling delay. Read/lock errors
stop the guard safely and are logged. The marker was checked on Android 14;
other Android versions may differ.

## Validation limits

Both files pass structural validation, linting and byte-identical codec/model
reload/save checks. The watch flow passed saved-graph simulations for popup
timing, charging, locks and error recovery. The bedtime flow passed simulations
including repeated unlock sessions and warning cancellation on screen-off.

The watch's device-specific battery read and the bedtime activity marker were
checked on a real phone. The newest popup UI and end-to-end bedtime behavior
have not yet been verified on every device. The web editor reads and edits
flows; it does not execute Android blocks.
