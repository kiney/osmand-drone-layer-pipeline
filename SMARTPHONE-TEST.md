# Phase 2 smartphone test

The Android repository deliberately requires the developer—not an automated
agent—to run Gradle. Use the safe `nightlyFree` package (`net.osmand.dev`), which
does not replace the production `net.osmand.plus` installation.

## 1. Build and install Legacy

Connect and unlock the phone, enable USB debugging, then run:

```bash
cd /home/kiney/dev/osmand/android
source ./.android-env.sh
adb devices -l

./gradlew :OsmAnd:assembleNightlyFreeLegacyArm64Debug
adb install -r \
  ./OsmAnd/build/outputs/apk/nightlyFreeLegacyArm64/debug/OsmAnd-nightlyFree-legacy-arm64-debug.apk
```

On first launch, keep the Nightly app's own app-specific storage. Do not select
a directory shared with the production OsmAnd installation and initially leave
cloud synchronization disabled.

## 2. Import the fixture OBF

Copy it to Downloads:

```bash
adb push \
  /home/kiney/dev/osmand/drone-layer/build/phase1/Germany_uas_fixture.obf \
  /sdcard/Download/Germany_uas_fixture.obf
```

Open `Germany_uas_fixture.obf` in the Android Files app and select **OsmAnd
Nightly**. OsmAnd has an explicit `.obf` import intent and copies the file into
its configured map directory. Restart OsmAnd Nightly after import if the map is
not indexed immediately.

## 3. Legacy test matrix

Navigate to **Hondelage** or directly to latitude `52.3140`, longitude
`10.6050`, zoom 15 or closer. All fixture zones are within roughly 1.5 km of
that point.

1. Open **Configure map** and switch **Drone zones** on and off. The orange,
   semi-transparent fill and outline must appear/disappear. Change profile and
   verify that the preference can differ between profiles.
2. Tap inside the simple zone. Its details must show authorization requirement,
   category, reasons, `0 m AGL` to `120 m AGL`, legal text, link, provider,
   dataset validity, and the flight-authorization disclaimer.
3. Tap around `52.3160, 10.6080`. This is an overlap; the multi-selection menu
   must offer both **Hondelage – einfache Testzone** and **Hondelage –
   überlappende Mehrfachzone**.
4. Inspect the second MultiPolygon part around `52.3090, 10.6200`.
5. Inspect the polygon-with-hole boundary around `52.3120, 10.5950`. The zone
   should be selectable there. At `52.3160, 10.5950`, inside its hole, that zone
   must neither be filled nor selected.
6. At `52.3030, 10.6070`, verify the unknown values and multiple names/links are
   still available rather than causing an error.
7. Select an online/raster base map and repeat the visibility and tap checks.

## 4. OpenGL test matrix

Build and install the OpenGL APK over the Nightly Legacy APK:

```bash
cd /home/kiney/dev/osmand/android
source ./.android-env.sh

./gradlew :OsmAnd:assembleNightlyFreeOpenglArm64Debug
adb install -r \
  ./OsmAnd/build/outputs/apk/nightlyFreeOpenglArm64/debug/OsmAnd-nightlyFree-opengl-arm64-debug.apk
```

Repeat all checks from section 3. In particular, verify interior taps,
overlapping-zone multi-selection, the hole, and all detail tags; these exercise
the OpenGL `ObfMapObject` selection path rather than the Legacy native path.

If either build fails, save the complete Gradle error output and stop before
installing an older APK—the already present Legacy APK predates this change.
