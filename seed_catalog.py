"""Download/refresh the Dota 2 hero and item catalog from OpenDota."""
import json
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

from database.connection import create_database, SessionLocal
from database.models import Hero, Item


API = "https://api.opendota.com/api"
CDN = "https://cdn.cloudflare.steamstatic.com"


def fetch_json(url: str):
    request = Request(url, headers={"User-Agent": "DraftMaster/1.0"})
    with urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def image_url(value, fallback):
    if value and str(value).startswith("http"):
        return value
    if value and str(value).startswith("/"):
        return CDN + str(value)
    return fallback


def seed_catalog():
    print("Получаю список героев...")
    heroes_data = fetch_json(f"{API}/heroStats")
    print("Получаю список предметов...")
    items_data = fetch_json(f"{API}/constants/items")

    create_database()
    with SessionLocal() as db:
        heroes_added = 0
        for raw in heroes_data:
            internal = raw.get("name", "").replace("npc_dota_hero_", "")
            display = raw.get("localized_name")
            if not internal or not display:
                continue
            hero = db.query(Hero).filter(Hero.name == internal).first()
            if hero is None:
                hero = Hero(name=internal)
                db.add(hero)
                heroes_added += 1
            hero.localized_name = display
            hero.primary_attribute = raw.get("primary_attr")
            hero.attack_type = raw.get("attack_type")
            hero.roles = ", ".join(raw.get("roles") or [])
            hero.image_url = image_url(
                raw.get("img"),
                f"{CDN}/apps/dota2/images/dota_react/heroes/{internal}.png",
            )

        items_added = 0
        for internal, raw in items_data.items():
            if not isinstance(raw, dict):
                continue
            display = raw.get("dname")
            if not display:
                continue
            item = db.query(Item).filter(Item.name == internal).first()
            if item is None:
                item = Item(name=internal, localized_name=display)
                db.add(item)
                items_added += 1
            item.localized_name = display
            item.cost = int(raw.get("cost") or 0)
            item.image_url = image_url(
                raw.get("img"),
                f"{CDN}/apps/dota2/images/dota_react/items/{internal}.png",
            )

        db.commit()
        print(f"Готово. Герои добавлены: {heroes_added}; предметы добавлены: {items_added}.")
        print(f"Всего героев в API: {len(heroes_data)}; предметов в API: {len(items_data)}.")


if __name__ == "__main__":
    try:
        seed_catalog()
    except (URLError, HTTPError, TimeoutError, json.JSONDecodeError) as error:
        raise SystemExit(f"Не удалось загрузить каталог: {error}")
