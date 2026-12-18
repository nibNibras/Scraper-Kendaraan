import random
import re
import time
import pandas as pd
from playwright.sync_api import sync_playwright

# Tambahkan atau sesuaikan URL hasil pencarian OLX agar total data unik mencapai 50-100+ baris
URLS = [
    "https://www.olx.co.id/items/q-yamaha-xsr",
    "https://www.olx.co.id/items/q-honda-vario",
    "https://www.olx.co.id/items/q-yamaha-nmax",
    "https://www.olx.co.id/items/q-toyota-avanza",
]

OUTPUT_CSV = "sample_olx.csv"
MAX_ROUNDS = 6


def clean_price(raw_text: str):
    digits = re.sub(r"\D", "", raw_text or "")
    return int(digits) if digits else None


def extract_year(parts: list[str], title: str) -> str:
    for p in parts:
        cleaned = p.strip()
        if re.fullmatch(r"(19|20)\d{2}", cleaned):
            return cleaned
    match = re.search(r"\b(19|20)\d{2}\b", title or "")
    return match.group(0) if match else ""


def is_location_line(text: str) -> bool:
    up = text.upper()
    return any(k in up for k in ["KOTA", "KAB", "JAKARTA", "SURABAYA", "BANDUNG", "MEDAN", "SEMARANG"]) or (
        "," in text and len(text) < 60
    )


def is_posted_line(text: str) -> bool:
    up = text.upper()
    return (
        "YANG LALU" in up
        or up in {"HARI INI", "KEMARIN"}
        or bool(re.fullmatch(r"\d{1,2}\s+(JAN|FEB|MAR|APR|MEI|JUN|JUL|AGU|SEP|OKT|NOV|DES)", up))
    )


def dismiss_notification_popup(page) -> None:
    try:
        btn = page.get_by_role("button", name=re.compile(r"tidak dulu", re.I))
        if btn.count() > 0 and btn.first.is_visible():
            btn.first.click()
            time.sleep(random.uniform(1, 2))
    except Exception:
        pass


def load_more_listings(page, max_rounds: int = MAX_ROUNDS) -> None:
    for putaran in range(max_rounds):
        page.mouse.wheel(0, 1400)
        time.sleep(random.uniform(2, 4))

        tombol_muat = page.get_by_role("button", name=re.compile(r"muat lainnya", re.I))
        if tombol_muat.count() == 0:
            tombol_muat = page.locator("button:has-text('Muat lainnya')")

        try:
            if tombol_muat.count() > 0 and tombol_muat.first.is_visible():
                tombol_muat.first.scroll_into_view_if_needed()
                tombol_muat.first.click()
                print(f"  Klik 'Muat lainnya' putaran ke-{putaran + 1}")
                time.sleep(random.uniform(2, 5))
            else:
                break
        except Exception:
            continue


def parse_listing_item(item) -> dict:
    href = item.get_attribute("href") or ""
    full_url = href if href.startswith("http") else f"https://www.olx.co.id{href}"

    lines = [line.strip() for line in item.inner_text().splitlines() if line.strip()]

    price_val = None
    for line in lines:
        if "RP" in line.upper() and "BLN" not in line.upper() and "JT/BLN" not in line.upper():
            price_val = clean_price(line)
            if price_val:
                break

    if price_val is None:
        for line in lines:
            if "RP" in line.upper():
                price_val = clean_price(line)
                if price_val:
                    break

    location = ""
    for line in lines:
        if is_location_line(line):
            location = line
            break

    posted_at = ""
    for line in reversed(lines):
        if is_posted_line(line):
            posted_at = line
            break

    # Pilih kandidat judul yang bukan harga/cicilan, bukan tahun saja, bukan lokasi, dan bukan waktu posting
    candidates = []
    for line in lines:
        up = line.upper()
        if line == location or line == posted_at:
            continue
        if re.fullmatch(r"(19|20)\d{2}", line):
            continue
        if "CICILAN" in up or "/BLN" in up:
            continue
        if up.startswith("RP ") and re.sub(r"[^\d]", "", line).isdigit():
            continue
        candidates.append(line)

    title = max(candidates, key=len) if candidates else ""
    year = extract_year(lines, title)

    img = item.locator("img").first
    image_url = img.get_attribute("src") if img.count() > 0 else ""

    return {
        "source": "OLX",
        "title": title,
        "price": price_val,
        "year": year,
        "location": location,
        "posted_at": posted_at,
        "url": full_url,
        "image_url": image_url or "",
    }


def main() -> None:
    rows = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()

        for idx, target_url in enumerate(URLS, start=1):
            print(f"[{idx}/{len(URLS)}] Membuka: {target_url}")
            try:
                page.goto(target_url, wait_until="domcontentloaded", timeout=60000)
                time.sleep(random.uniform(3, 5))
                dismiss_notification_popup(page)

                load_more_listings(page, max_rounds=MAX_ROUNDS)

                links = page.locator("a[href*='/item/']")
                total = links.count()
                print(f"  Ditemukan {total} elemen link /item/")

                for i in range(total):
                    try:
                        rows.append(parse_listing_item(links.nth(i)))
                    except Exception as e:
                        print(f"  Lewati item ke-{i}: {e}")
                        continue
            except Exception as e:
                print(f"  Gagal memproses URL {target_url}: {e}")
                continue

        browser.close()

    df = pd.DataFrame(rows)
    if not df.empty:
        df = df[df["url"] != ""].drop_duplicates(subset=["url"], keep="first")
        df["price"] = df["price"].astype("Int64")

    df.to_csv(OUTPUT_CSV, index=False, encoding="utf-8-sig")
    print(f"\nSelesai! Total baris unik tersimpan di {OUTPUT_CSV}: {len(df)}")
    if not df.empty:
        print(df[["title", "price", "year", "location"]].head(10))


if __name__ == "__main__":
    main()