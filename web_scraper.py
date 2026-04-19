

import requests
from bs4 import BeautifulSoup
import json
import csv
import time
import re
from urllib.parse import urljoin, urlparse, urlencode, quote_plus
from dataclasses import dataclass, asdict
from typing import Optional
import logging


logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s] %(message)s"
)
log = logging.getLogger(__name__)


@dataclass
class Product:
    naziv: str = ""
    cijena: str = ""
    valuta: str = ""
    url: str = ""
    slika: str = ""
    opis: str = ""
    dostupnost: str = ""
    ocjena: str = ""
    stranica: str = ""





PRODUCT_SELECTORS = [

    "[class*='product-item']",
    "[class*='product-card']",
    "[class*='product_item']",
    "[class*='product_card']",
    "[class*='product-tile']",
    "[class*='item-card']",
    "[class*='search-result']",
    "[class*='product-list'] li",
    "[class*='products-grid'] li",
    "[class*='product-grid'] li",
    "[class*='listing-item']",
    "[class*='shop-item']",
    "[class*='goods-item']",

    "li.product",
    ".woocommerce-loop-product",

    ".product-item",
    ".grid-product",

    ".product-item",
    ".item.product",

    ".product-thumb",

    ".product_list .ajax_block_product",

    "article[class*='product']",
    "article[class*='item']",
    "div[data-product-id]",
    "div[data-item-id]",
    "li[data-product-id]",
]

NAME_SELECTORS = [
    "[class*='product-title']",
    "[class*='product-name']",
    "[class*='product_name']",
    "[class*='product_title']",
    "[class*='item-name']",
    "[class*='item-title']",
    "[class*='product__title']",
    "h1", "h2", "h3", "h4",
    ".title", ".name",
]

PRICE_SELECTORS = [
    "[class*='price']",
    "[class*='Price']",
    "[data-price]",
    "span.amount",
    ".woocommerce-Price-amount",
    ".price-box",
    ".regular-price",
    ".special-price",
    "[itemprop='price']",
]

IMAGE_SELECTORS = [
    "img[class*='product']",
    "img[class*='Product']",
    "img[data-src]",
    "img[src]",
]

AVAILABILITY_SELECTORS = [
    "[class*='stock']",
    "[class*='availability']",
    "[class*='in-stock']",
    "[class*='out-of-stock']",
    "[itemprop='availability']",
]

RATING_SELECTORS = [
    "[class*='rating']",
    "[class*='stars']",
    "[class*='star-rating']",
    "[itemprop='ratingValue']",
    "[data-rating]",
]


SEARCH_URL_PATTERNS = [
    "search?q={q}",
    "search?query={q}",
    "search?s={q}",
    "search?keyword={q}",
    "search?search={q}",
    "catalogsearch/result/?q={q}",
    "/?s={q}",
    "/pretraga?q={q}",
    "/search/{q}",
    "/products?q={q}",
]




def get_headers(url: str) -> dict:
    """Realni browser headeri kako bi se izbjeglo blokiranje."""
    return {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "hr-HR,hr;q=0.9,en-US;q=0.8,en;q=0.7",
        "Accept-Encoding": "gzip, deflate, br",
        "Referer": url,
        "Connection": "keep-alive",
    }


def fetch(url: str, session: requests.Session, timeout: int = 15) -> Optional[BeautifulSoup]:

    try:
        resp = session.get(url, headers=get_headers(url), timeout=timeout)
        resp.raise_for_status()
        return BeautifulSoup(resp.text, "html.parser")
    except requests.exceptions.HTTPError as e:
        log.warning(f"HTTP greška {e.response.status_code} za: {url}")
    except requests.exceptions.ConnectionError:
        log.error(f"Ne mogu se spojiti na: {url}")
    except requests.exceptions.Timeout:
        log.warning(f"Timeout za: {url}")
    except Exception as e:
        log.error(f"Neočekivana greška: {e}")
    return None


def extract_text(element, selectors: list[str]) -> str:

    for sel in selectors:
        try:
            found = element.select_one(sel)
            if found:
                return found.get_text(strip=True)
        except Exception:
            continue
    return ""


def extract_price(element) -> tuple[str, str]:

    for sel in PRICE_SELECTORS:
        try:
            found = element.select_one(sel)
            if found:
                raw = found.get_text(strip=True)

                numbers = re.findall(r"[\d.,]+", raw)
                price = numbers[0] if numbers else raw
                # Valuta
                currency_symbols = {"€": "EUR", "$": "USD", "£": "GBP", "kn": "HRK", "KM": "BAM"}
                currency = ""
                for sym, code in currency_symbols.items():
                    if sym in raw:
                        currency = code
                        break
                if not currency:
                    currency_match = re.search(r"[A-Z]{3}", raw)
                    currency = currency_match.group(0) if currency_match else ""
                return price, currency
        except Exception:
            continue
    return "", ""


def extract_image(element, base_url: str) -> str:

    for sel in IMAGE_SELECTORS:
        try:
            img = element.select_one(sel)
            if img:
                src = img.get("data-src") or img.get("data-lazy-src") or img.get("src") or ""
                if src and not src.startswith("data:"):
                    return urljoin(base_url, src)
        except Exception:
            continue
    return ""


def extract_link(element, base_url: str) -> str:

    a = element.find("a", href=True)
    if a:
        return urljoin(base_url, a["href"])
    return ""


def detect_product_containers(soup: BeautifulSoup) -> list:


    for sel in PRODUCT_SELECTORS:
        try:
            results = soup.select(sel)
            if len(results) >= 2:  # Minimalno 2 da izbjegnemo lažne hitove
                log.info(f"Koristi selektor: '{sel}' → {len(results)} proizvoda")
                return results
        except Exception:
            continue


    log.warning("Poznati selektori nisu pronašli proizvode, koristim heuristiku...")
    candidates = {}
    for el in soup.find_all(True):
        if el.find(class_=re.compile(r"price", re.I)):
            parent = el.parent
            if parent:
                tag_class = f"{parent.name}.{' '.join(parent.get('class', []))}"
                candidates[tag_class] = candidates.get(tag_class, 0) + 1

    if candidates:
        best = max(candidates, key=candidates.get)
        tag, *classes = best.split(".")
        results = soup.find_all(tag, class_=classes[0] if classes else True)
        if results:
            log.info(f"Heuristika pronašla: '{best}' → {len(results)} stavki")
            return results

    return []


def build_search_url(base_url: str, keyword: str, soup: BeautifulSoup) -> Optional[str]:


    encoded = quote_plus(keyword)


    for form in soup.find_all("form"):
        action = form.get("action", "")
        inputs = form.find_all("input")
        for inp in inputs:
            inp_type = inp.get("type", "").lower()
            inp_name = inp.get("name", "").lower()
            if inp_type in ("search", "text") or any(k in inp_name for k in ("q", "query", "search", "keyword", "s")):
                params = {}
                for other_inp in inputs:
                    if other_inp.get("type") not in ("submit", "button", "image"):
                        name = other_inp.get("name")
                        if name and name != inp.get("name"):
                            params[name] = other_inp.get("value", "")
                params[inp.get("name", "q")] = keyword
                search_action = urljoin(base_url, action) if action else base_url
                return f"{search_action}?{urlencode(params)}"


    domain = urlparse(base_url).scheme + "://" + urlparse(base_url).netloc
    for pattern in SEARCH_URL_PATTERNS:
        url = f"{domain}/{pattern.replace('{q}', encoded)}"
        log.debug(f"Pokušavam search URL: {url}")
        return url

    return None




class WebShopScraper:
    def __init__(self, delay: float = 1.5):

        self.session = requests.Session()
        self.delay = delay

    def scrape(
        self,
        shop_url: str,
        keyword: str,
        max_pages: int = 3,
        max_results: int = 50,
    ) -> list[Product]:


        if not shop_url.startswith("http"):
            shop_url = "https://" + shop_url

        base_url = urlparse(shop_url).scheme + "://" + urlparse(shop_url).netloc
        log.info(f"Ciljni shop: {base_url}")
        log.info(f"Ključna riječ: '{keyword}'")


        log.info("Dohvaćam početnu stranicu...")
        home_soup = fetch(shop_url, self.session)
        if not home_soup:
            log.error("Ne mogu dohvatiti početnu stranicu. Provjeri URL.")
            return []


        search_url = build_search_url(base_url, keyword, home_soup)
        if not search_url:
            log.error("Ne mogu pronaći search URL za ovaj shop.")
            return []

        log.info(f"Search URL: {search_url}")
        time.sleep(self.delay)

        all_products: list[Product] = []
        current_url = search_url

        for page_num in range(1, max_pages + 1):
            if len(all_products) >= max_results:
                break

            log.info(f"Scrapin stranica {page_num}: {current_url}")
            soup = fetch(current_url, self.session)
            if not soup:
                break


            containers = detect_product_containers(soup)
            if not containers:
                log.warning(f"Stranica {page_num}: Nisu pronađeni proizvodi.")
                break

            log.info(f"Pronađeno {len(containers)} potencijalnih proizvoda na stranici {page_num}.")

            for container in containers:
                if len(all_products) >= max_results:
                    break

                naziv = extract_text(container, NAME_SELECTORS)
                if not naziv:
                    continue
                cijena, valuta = extract_price(container)
                url = extract_link(container, base_url)
                slika = extract_image(container, base_url)
                dostupnost = extract_text(container, AVAILABILITY_SELECTORS)
                ocjena = extract_text(container, RATING_SELECTORS)

                p = Product(
                    naziv=naziv,
                    cijena=cijena,
                    valuta=valuta,
                    url=url,
                    slika=slika,
                    dostupnost=dostupnost,
                    ocjena=ocjena,
                    stranica=str(page_num),
                )
                all_products.append(p)


            next_url = self._find_next_page(soup, current_url, base_url)
            if not next_url or next_url == current_url:
                log.info("Nema više stranica.")
                break
            current_url = next_url
            time.sleep(self.delay)

        log.info(f"Ukupno pronađeno proizvoda: {len(all_products)}")
        return all_products

    def _find_next_page(self, soup: BeautifulSoup, current_url: str, base_url: str) -> Optional[str]:

        next_keywords = ["next", "sljedeća", "sledeća", "»", ">", "następna", "weiter"]
        for a in soup.find_all("a", href=True):
            text = a.get_text(strip=True).lower()
            aria = a.get("aria-label", "").lower()
            rel = a.get("rel", [])
            if (
                any(k in text for k in next_keywords)
                or any(k in aria for k in next_keywords)
                or "next" in rel
            ):
                href = urljoin(base_url, a["href"])
                if href != current_url:
                    return href


        if "page=" in current_url:
            return re.sub(r"page=(\d+)", lambda m: f"page={int(m.group(1))+1}", current_url)

        return None



    def save_csv(self, products: list[Product], filename: str = "rezultati.csv"):
        if not products:
            log.warning("Nema proizvoda za export.")
            return
        with open(filename, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=asdict(products[0]).keys())
            writer.writeheader()
            writer.writerows([asdict(p) for p in products])
        log.info(f"Rezultati sačuvani u: {filename}")

    def save_json(self, products: list[Product], filename: str = "rezultati.json"):
        if not products:
            log.warning("Nema proizvoda za export.")
            return
        with open(filename, "w", encoding="utf-8") as f:
            json.dump([asdict(p) for p in products], f, ensure_ascii=False, indent=2)
        log.info(f"Rezultati sačuvani u: {filename}")

    def print_table(self, products: list[Product]):
        if not products:
            print("Nema rezultata.")
            return
        print(f"\n{'='*70}")
        print(f"{'NAZIV':<35} {'CIJENA':<12} {'VALUTA':<6} {'STR.':<5}")
        print(f"{'-'*70}")
        for p in products:
            naziv = (p.naziv[:32] + "...") if len(p.naziv) > 35 else p.naziv
            print(f"{naziv:<35} {p.cijena:<12} {p.valuta:<6} {p.stranica:<5}")
        print(f"{'='*70}")
        print(f"Ukupno: {len(products)} proizvoda\n")




if __name__ == "__main__":
    print("=" * 50)
    print("  Universal Web Shop Scraper")
    print("=" * 50)

    shop_url = input("\nUpiši URL web shopa: ").strip()
    keyword  = input("Što tražiš?: ").strip()
    max_pgs  = input("Koliko stranica pretražiti? [default: 3]: ").strip()
    max_res  = input("Maks. broj rezultata? [default: 50]: ").strip()

    max_pgs = int(max_pgs) if max_pgs.isdigit() else 3
    max_res = int(max_res) if max_res.isdigit() else 50

    scraper = WebShopScraper(delay=1.5)
    products = scraper.scrape(
        shop_url=shop_url,
        keyword=keyword,
        max_pages=max_pgs,
        max_results=max_res,
    )

    scraper.print_table(products)

    if products:
        safe_keyword = re.sub(r"[^\w]", "_", keyword)
        scraper.save_csv(products, f"{safe_keyword}_rezultati.csv")
        scraper.save_json(products, f"{safe_keyword}_rezultati.json")