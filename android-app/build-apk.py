import math
import os
import re
import shutil
import struct
import subprocess
import sys
import zipfile
import zlib

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
APP_DIR = os.path.abspath(os.path.dirname(__file__))
TOOLCHAIN = os.environ.get(
    "FUMIKIRI_ANDROID_TOOLCHAIN",
    os.path.join(os.path.expanduser("~"), ".fumikiri-android-toolchain"),
)
OUT_APK = os.path.join(ROOT, "Fumikiri3D-Tablet.apk")


def find_file(base_dir, target_name):
    for r, _, files in os.walk(base_dir):
        if target_name in files:
            return os.path.join(r, target_name)
    raise FileNotFoundError(f"Could not find {target_name} under {base_dir}")


def write_png(path, width, height, rgba_bytes):
    def chunk(tag, data):
        return (
            struct.pack("!I", len(data))
            + tag
            + data
            + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    raw = bytearray()
    stride = width * 4
    for y in range(height):
        raw.append(0)
        raw.extend(rgba_bytes[y * stride : (y + 1) * stride])

    ihdr = struct.pack("!IIBBBBB", width, height, 8, 6, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + chunk(b"IEND", b"")
    )
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)


def render_fumikiri_icon(size):
    """Procedurally draws a crisp Japanese Fumikiri launcher icon (crossbuck + twin red lamps + yellow-black boom)."""
    buf = bytearray(size * size * 4)

    def blend(x, y, r, g, b, a=255):
        if x < 0 or y < 0 or x >= size or y >= size or a <= 0:
            return
        idx = (y * size + x) * 4
        if a >= 255:
            buf[idx], buf[idx + 1], buf[idx + 2], buf[idx + 3] = r, g, b, 255
        else:
            fa = a / 255.0
            inv = 1.0 - fa
            buf[idx] = int(r * fa + buf[idx] * inv)
            buf[idx + 1] = int(g * fa + buf[idx + 1] * inv)
            buf[idx + 2] = int(b * fa + buf[idx + 2] * inv)
            buf[idx + 3] = min(255, int(a + buf[idx + 3] * inv))

    cx = size * 0.5
    cy = size * 0.5
    rad = size * 0.44
    corner = size * 0.22

    for y in range(size):
        ny = y / size
        for x in range(size):
            nx = x / size
            # Rounded square badge SDF
            dx = max(abs(x - cx) - (rad - corner), 0.0)
            dy = max(abs(y - cy) - (rad - corner), 0.0)
            dist = math.hypot(dx, dy) - corner
            if dist > 1.0:
                continue
            alpha = 255 if dist < 0 else int(max(0.0, 1.0 - dist) * 255)

            # Deep twilight-sky gradient background
            bg_r = int(20 + 26 * ny)
            bg_g = int(42 + 64 * (1.0 - abs(ny - 0.35)))
            bg_b = int(95 + 75 * (1.0 - ny))
            blend(x, y, bg_r, bg_g, bg_b, alpha)

            # Yellow-black striped vertical pole center
            if abs(nx - 0.5) < 0.048 and ny > 0.14 and ny < 0.90:
                band = int((ny * 12)) % 2
                if band == 0:
                    blend(x, y, 250, 204, 21, alpha)
                else:
                    blend(x, y, 24, 24, 30, alpha)

            # White & black X-crossbuck (踏切警標) centered at (0.5, 0.35)
            ux = nx - 0.5
            uy = ny - 0.34
            # Two rotated rectangles at ±34 deg
            c, s = math.cos(0.58), math.sin(0.58)
            for sign in (1, -1):
                rx = ux * c + uy * (sign * s)
                ry = -ux * (sign * s) + uy * c
                if abs(rx) < 0.28 and abs(ry) < 0.048:
                    if abs(rx) > 0.255 or abs(ry) > 0.036 or (0.19 < abs(rx) < 0.23):
                        blend(x, y, 20, 24, 34, alpha)
                    else:
                        blend(x, y, 248, 250, 252, alpha)

            # Horizontal lamp bar at y = 0.56
            if abs(ny - 0.56) < 0.022 and abs(nx - 0.5) < 0.25:
                blend(x, y, 30, 41, 59, alpha)

            # Twin red warning lamps with bright left glow!
            for lx, lit in ((0.31, True), (0.69, False)):
                ld = math.hypot(nx - lx, ny - 0.56)
                if lit and ld < 0.21:
                    glow_a = int(max(0.0, (1.0 - ld / 0.21) ** 2) * 185 * (alpha / 255.0))
                    blend(x, y, 255, 50, 40, glow_a)
                if ld < 0.105:
                    blend(x, y, 22, 28, 40, alpha)
                if ld < 0.082:
                    if lit:
                        t = max(0.0, 1.0 - ld / 0.082)
                        blend(x, y, 255, int(45 + 185 * t * t), int(45 + 150 * t * t), alpha)
                    else:
                        blend(x, y, 130, 24, 28, alpha)

            # Diagonal yellow-black crossing boom bar across lower area (ny ~ 0.78)
            if abs(ny - 0.79) < 0.052 and 0.10 < nx < 0.90:
                stripe = int((nx + ny) * 14) % 2
                if stripe == 0:
                    blend(x, y, 250, 204, 21, alpha)
                else:
                    blend(x, y, 22, 24, 30, alpha)

    return bytes(buf)


def generate_icons():
    densities = [
        ("mipmap-mdpi", 48),
        ("mipmap-hdpi", 72),
        ("mipmap-xhdpi", 96),
        ("mipmap-xxhdpi", 144),
        ("mipmap-xxxhdpi", 192),
    ]
    for folder, sz in densities:
        out_path = os.path.join(APP_DIR, "res", folder, "ic_launcher.png")
        write_png(out_path, sz, sz, render_fumikiri_icon(sz))
    print("Generated launcher icons for all densities.")


def sync_offline_html():
    src_html = os.path.join(ROOT, "fumikiri-3d.html")
    dst_html = os.path.join(APP_DIR, "assets", "www", "index.html")
    oc_path = os.path.join(APP_DIR, "assets", "www", "lib", "OrbitControls.js")
    os.makedirs(os.path.dirname(dst_html), exist_ok=True)
    html = open(src_html, "r", encoding="utf-8").read()

    # Patch OrbitControls.js to use direct relative import (no importmap needed on older Android WebView!)
    if os.path.exists(oc_path):
        oc = open(oc_path, "r", encoding="utf-8").read()
        oc_patched = re.sub(r"""from\s+['"]three['"]""", "from './three.module.js'", oc)
        if oc_patched != oc:
            with open(oc_path, "w", encoding="utf-8") as f:
                f.write(oc_patched)

    # Remove CDN importmap and use direct relative ES module imports for maximum Android 7-15 WebView compatibility
    html_offline = re.sub(r'\s*<script type="importmap">[\s\S]*?</script>', "", html, count=1)
    html_offline = html_offline.replace(
        "import * as THREE from 'three';",
        "import * as THREE from './lib/three.module.js';"
    )
    html_offline = html_offline.replace(
        "import { OrbitControls } from 'three/addons/controls/OrbitControls.js';",
        "import { OrbitControls } from './lib/OrbitControls.js';"
    )
    assert "./lib/three.module.js" in html_offline and "./lib/OrbitControls.js" in html_offline
    with open(dst_html, "w", encoding="utf-8") as f:
        f.write(html_offline)
    print(f"Synced offline HTML (direct ESM imports) -> {dst_html} ({len(html_offline)} chars)")


def run(cmd, **kwargs):
    print(">>", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, **kwargs)


def build_apk():
    generate_icons()
    sync_offline_html()

    java_exe = find_file(os.path.join(TOOLCHAIN, "jdk17"), "java.exe")
    javac_exe = find_file(os.path.join(TOOLCHAIN, "jdk17"), "javac.exe")
    keytool_exe = find_file(os.path.join(TOOLCHAIN, "jdk17"), "keytool.exe")
    aapt2_exe = find_file(os.path.join(TOOLCHAIN, "build-tools"), "aapt2.exe")
    zipalign_exe = find_file(os.path.join(TOOLCHAIN, "build-tools"), "zipalign.exe")
    d8_jar = find_file(os.path.join(TOOLCHAIN, "build-tools"), "d8.jar")
    apksigner_jar = find_file(os.path.join(TOOLCHAIN, "build-tools"), "apksigner.jar")
    android_jar = find_file(os.path.join(TOOLCHAIN, "platform-34"), "android.jar")

    # Stage into pure-ASCII scratch path because Windows aapt2.exe does not support Unicode paths
    build_dir = os.path.join(TOOLCHAIN, "work_build")
    if os.path.exists(build_dir):
        shutil.rmtree(build_dir)
    stage_app = os.path.join(build_dir, "app")
    shutil.copytree(APP_DIR, stage_app, ignore=shutil.ignore_patterns("build", "*.jks"))

    gen_dir = os.path.join(build_dir, "gen")
    obj_dir = os.path.join(build_dir, "obj")
    dex_dir = os.path.join(build_dir, "dex")
    res_flat = os.path.join(build_dir, "res.zip")
    os.makedirs(gen_dir, exist_ok=True)
    os.makedirs(obj_dir, exist_ok=True)
    os.makedirs(dex_dir, exist_ok=True)

    # 1. Compile Android resources
    run([aapt2_exe, "compile", "--dir", os.path.join(stage_app, "res"), "-o", res_flat])

    # 2. Link resources + AndroidManifest + offline assets into base APK
    unaligned_apk = os.path.join(build_dir, "app-unaligned.apk")
    run([
        aapt2_exe, "link",
        "-I", android_jar,
        "--manifest", os.path.join(stage_app, "AndroidManifest.xml"),
        "-A", os.path.join(stage_app, "assets"),
        "--java", gen_dir,
        "-o", unaligned_apk,
        res_flat,
    ])

    # 3. Compile Java sources (MainActivity + generated R.java)
    java_files = [
        os.path.join(stage_app, "src", "com", "fumikiri", "simulator3d", "MainActivity.java"),
        os.path.join(gen_dir, "com", "fumikiri", "simulator3d", "R.java"),
    ]
    run([
        javac_exe,
        "-source", "1.8",
        "-target", "1.8",
        "-encoding", "UTF-8",
        "-bootclasspath", android_jar,
        "-classpath", android_jar,
        "-d", obj_dir,
        *java_files,
    ])

    # 4. Dex compiled class files with d8
    class_files = []
    for r, _, files in os.walk(obj_dir):
        for fn in files:
            if fn.endswith(".class"):
                class_files.append(os.path.join(r, fn))
    run([
        java_exe, "-cp", d8_jar, "com.android.tools.r8.D8",
        "--min-api", "24",
        "--lib", android_jar,
        "--output", dex_dir,
        *class_files,
    ])

    # 5. Add classes.dex into unaligned APK
    with zipfile.ZipFile(unaligned_apk, "a", compression=zipfile.ZIP_DEFLATED) as z:
        z.write(os.path.join(dex_dir, "classes.dex"), "classes.dex")

    # 6. Zipalign (4-byte page alignment)
    aligned_apk = os.path.join(build_dir, "app-aligned.apk")
    run([zipalign_exe, "-p", "-f", "4", unaligned_apk, aligned_apk])

    # 7. Generate release keystore in ASCII path if missing, copy back to android-app/
    keystore_persist = os.path.join(APP_DIR, "fumikiri-release.jks")
    keystore_stage = os.path.join(build_dir, "fumikiri-release.jks")
    if os.path.exists(keystore_persist):
        shutil.copy2(keystore_persist, keystore_stage)
    else:
        run([
            keytool_exe, "-genkeypair", "-v",
            "-keystore", keystore_stage,
            "-alias", "fumikiri",
            "-keyalg", "RSA",
            "-keysize", "2048",
            "-validity", "10000",
            "-storepass", "fumikiri2026",
            "-keypass", "fumikiri2026",
            "-dname", "CN=Fumikiri3D, OU=KidsApp, O=Fumikiri, L=Tokyo, S=Tokyo, C=JP",
        ])
        shutil.copy2(keystore_stage, keystore_persist)

    signed_stage_apk = os.path.join(build_dir, "Fumikiri3D-Tablet.apk")
    run([
        java_exe, "-jar", apksigner_jar, "sign",
        "--ks", keystore_stage,
        "--ks-key-alias", "fumikiri",
        "--ks-pass", "pass:fumikiri2026",
        "--key-pass", "pass:fumikiri2026",
        "--out", signed_stage_apk,
        aligned_apk,
    ])

    # 8. Verify signed APK!
    run([java_exe, "-jar", apksigner_jar, "verify", "--verbose", signed_stage_apk])

    shutil.copy2(signed_stage_apk, OUT_APK)
    shutil.rmtree(build_dir, ignore_errors=True)
    size_kb = os.path.getsize(OUT_APK) / 1024.0
    print(f"\nSUCCESS! Built & verified signed offline APK:\n  {OUT_APK} ({size_kb:.1f} KB)")


if __name__ == "__main__":
    build_apk()
