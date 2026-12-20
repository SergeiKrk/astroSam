#!/usr/bin/env python3
"""Деплой astroSam на jino.ru через FTPS + PHP-распаковщик."""

import os
import sys
import io
import zipfile
import subprocess
import json
from urllib.parse import urlsplit, unquote
from urllib.request import urlopen
from xml.etree import ElementTree as ET
from ftplib import FTP_TLS

FTP_HOST = "ksv-ulru.myjino.ru"
FTP_PORT = 21
FTP_USER = "ksv-ulru_samogoncalc"
FTP_PASS = os.environ.get("JINO_FTP_PASSWORD")

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
DIST_DIR = os.path.join(PROJECT_DIR, "dist")
ZIP_PATH = os.path.join(PROJECT_DIR, "dist.zip")

UNZIP_PHP = """<?php
// Удаляем index.html чтобы гарантировать перезапись
if (file_exists('index.html')) {
    unlink('index.html');
}

$zip = new ZipArchive;
if ($zip->open('dist.zip') === TRUE) {
    $zip->extractTo('.');
    $zip->close();
    unlink('dist.zip');
    unlink(__FILE__);
    echo 'OK';
} else {
    http_response_code(500);
    echo 'FAIL: cannot open dist.zip';
}
"""

def run(cmd, cwd=PROJECT_DIR):
    print(f"  ⚡ {cmd}")
    r = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        print(f"  ❌ {r.stderr.strip()}")
        sys.exit(1)


def build():
    print("📦 Сборка...")
    run("npm test")
    print("  ✅ OK")


def zip_dist():
    print("🗜️  dist.zip...")
    if os.path.exists(ZIP_PATH):
        os.remove(ZIP_PATH)
    with zipfile.ZipFile(ZIP_PATH, 'w', zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(DIST_DIR):
            for f in files:
                fp = os.path.join(root, f)
                arcname = os.path.relpath(fp, DIST_DIR)
                zf.write(fp, arcname)
    mb = os.path.getsize(ZIP_PATH) / (1024*1024)
    print(f"  ✅ {mb:.1f} MB")


def sitemap_urls(xml, element="url"):
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    tree = ET.fromstring(xml)
    return [loc.text for loc in tree.findall(f"s:{element}/s:loc", ns) if loc.text]


def verify_archive():
    # Compare against both the checked-in published URL list and the live sitemap.
    baseline_path = os.path.join(PROJECT_DIR, "tests", "published-urls.json")
    with open(baseline_path, encoding="utf-8") as file:
        required = set(json.load(file))
    with urlopen("https://samogoncalc.ru/sitemap-index.xml", timeout=20) as response:
        maps = sitemap_urls(response.read(), "sitemap")
    if not maps:
        raise RuntimeError("Не удалось получить карту действующего сайта")
    for sitemap in maps:
        with urlopen(sitemap, timeout=20) as response:
            urls = sitemap_urls(response.read())
        if not urls:
            raise RuntimeError(f"Пустая карта действующего сайта: {sitemap}")
        required.update(urls)

    def route(url):
        return unquote(urlsplit(url).path).rstrip("/") or "/"

    with zipfile.ZipFile(ZIP_PATH) as archive:
        files = set(archive.namelist())
        generated = set()
        for filename in files:
            if filename.startswith("sitemap-") and filename.endswith(".xml") and filename != "sitemap-index.xml":
                generated.update(route(url) for url in sitemap_urls(archive.read(filename)))
        missing = []
        for url in sorted(required):
            path = route(url)
            filename = path.lstrip("/")
            options = {filename, (filename + "/" if filename else "") + "index.html"}
            if path not in generated or not options.intersection(files):
                missing.append(url)
    if missing:
        raise RuntimeError("В архиве отсутствуют опубликованные страницы:\n" + "\n".join(missing))
    print(f"  ✅ Сохранено опубликованных URL: {len({route(url) for url in required})}")


def ftp_upload():
    if not FTP_PASS:
        raise RuntimeError("Укажите JINO_FTP_PASSWORD в переменных окружения")
    print("📤 FTP загрузка...")
    ftp = FTP_TLS()
    ftp.connect(FTP_HOST, FTP_PORT, timeout=60)
    ftp.login(FTP_USER, FTP_PASS)
    ftp.prot_p()

    # Загружаем dist.zip
    size_mb = os.path.getsize(ZIP_PATH) / (1024*1024)
    print(f"  Загружаю dist.zip ({size_mb:.1f} MB)...")
    with open(ZIP_PATH, 'rb') as f:
        ftp.storbinary('STOR dist.zip', f, callback=lambda b: None)
    print("  ✅ dist.zip")

    # Загружаем распаковщик
    ftp.storbinary('STOR unzip.php', io.BytesIO(UNZIP_PHP.encode()))
    print("  ✅ unzip.php")

    ftp.quit()
    print("  ✅ FTP готово")


def main():
    print("🚀 Деплой samogoncalc.ru\n")

    if '--upload-only' in sys.argv:
        if not os.path.exists(ZIP_PATH):
            print("❌ dist.zip не найден. Сделайте сборку сначала.")
            sys.exit(1)
    else:
        build()
        zip_dist()

    try:
        verify_archive()
    except (OSError, ValueError, RuntimeError, ET.ParseError, zipfile.BadZipFile) as error:
        print(f"❌ Публикация остановлена: {error}")
        sys.exit(1)

    ftp_upload()

    print(f"\n🔗 Открой https://samogoncalc.ru/unzip.php для распаковки")
    print(f"   (страница удалится сама после распаковки)")


if __name__ == '__main__':
    main()
