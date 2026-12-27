# Divya's Collection - Android App Wrapper

This folder contains the complete architecture and configuration to convert your "Divya's Collection" web app into a native Android app (APK & AAB for Google Play Store).

## Approach: Progressive Web App (PWA) & WebView Wrapper
Since your FastAPI backend is live on Render (`https://divya-s-collection.onrender.com`), the best, most professional way to build the Android app without rewriting your backend is a **Trusted Web Activity (TWA) / WebView Wrapper**. This ensures your live products, cart, WhatsApp button, and admin panel update instantly inside the mobile app!

---

## Files Included:
1. `AndroidManifest.xml` — Android app permissions & configuration.
2. `MainActivity.java` — WebView wrapper connecting the app to `https://divya-s-collection.onrender.com`.
3. `build.gradle` — App build configuration.
4. `download.html` — Ready-to-use HTML snippet to host your APK download button on your website.

---

## How to Build the APK & Publish to Play Store:

### Option A: Using Bubblewrap (Official Google PWA-to-Android Tool)
1. Install Node.js on your computer.
2. Install Bubblewrap: `npm install -g @bubblewrap/cli`
3. Initialize the project: `bubblewrap init --manifest=https://divya-s-collection.onrender.com/static/manifest.webmanifest`
4. Build the APK & AAB: `bubblewrap build`
5. Upload the generated `.aab` file to the **Google Play Console**.

### Option B: Using Android Studio (WebView Wrapper)
1. Open Android Studio and create a new **Empty Views Activity** project named `Divya's Collection`.
2. Replace `MainActivity.java` with the code provided in this folder.
3. Build → **Build Bundle(s) / APK(s)** → **Build APK(s)** to get your direct download file (`app-release.apk`).
4. Host `app-release.apk` in your `static/downloads/` folder so customers can download it directly from your website!
