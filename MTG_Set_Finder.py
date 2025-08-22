import requests
import json
import os
import time
from datetime import datetime

CACHE_PATH = "cached_mtg_sets.json" # to cache all the cards
COMMANDER_CACHE_PATH = "commander_cache.json"  # To cache commander names
CARD_PATH = "cards.txt"

VALID_SET_TYPES = [
    "expansion",
    "core",
    "commander",
    "masters",
    "draft_innovation",
    "duel_deck",
    "planechase",
    "archenemy",
    "starter"
]

set_types = {}
all_sets_data = None


def get_mtg_data():
    global all_sets_data
    url = "https://api.scryfall.com/sets"
    response = requests.get(url)
    response.raise_for_status()
    sets_data = response.json()
    all_sets_data = sets_data


def get_all_sets():
    set_codes = []
    for s in all_sets_data["data"]:
        if s["code"] in ["plst"]:
            continue
        set_types[s["set_type"]] = True
        if s["set_type"] in VALID_SET_TYPES:
            set_codes.append(s["code"].upper())
    return set_codes


def fetch_cards_for_set(set_code, set_type):
    url = "https://api.scryfall.com/cards/search"
    params = {"q": f"set:{set_code.lower()}"}
    grouped = {} if set_type == "commander" else []

    while url:
        response = requests.get(url, params=params)
        if response.status_code == 404:
            break
        response.raise_for_status()
        data = response.json()

        for card in data["data"]:
            name = card["name"]
            cnum = card.get("collector_number", "")
            if not cnum:
                continue

            if set_type == "commander":
                prefix = cnum[0].upper()
                grouped.setdefault(prefix, []).append(card)
            else:
                grouped.append(name)

        url = data.get("next_page")
        params = None
        time.sleep(0.1)

    if set_type == "commander":
        if len(grouped) == 1:
            single_list = next(iter(grouped.values()))
            return {set_code: [card["name"] for card in single_list]}
        else:
            return {
                set_code: {prefix: [card["name"] for card in cards] for prefix, cards in grouped.items()}
            }
    else:
        return {set_code: grouped}


def load_commander_cache():
    if os.path.exists(COMMANDER_CACHE_PATH):
        try:
            with open(COMMANDER_CACHE_PATH, "r") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def save_commander_cache(cache):
    with open(COMMANDER_CACHE_PATH, "w") as f:
        json.dump(cache, f, indent=2)


def load_mtg_sets():
    cached_data = {}

    if not os.path.exists(CACHE_PATH):
        print("Cache missing, creating cache...")
        cached_data = build_set_dictionary()
    else:
        try:
            with open(CACHE_PATH, "r") as f:
                cached_data = json.load(f)
        except Exception:
            cached_data = {}

        all_set_codes = get_all_sets()
        cached_set_codes = set(k for k in cached_data.keys())
        missing_set_codes = [code for code in all_set_codes if code not in cached_set_codes]

        if len(missing_set_codes) > 0:
            print("Cache missing sets, fetching missing sets...")
            print(f"Found {len(missing_set_codes)} missing sets to fetch.")

            for i, code in enumerate(missing_set_codes, 1):
                print(f"[{i}/{len(missing_set_codes)}] Fetching {code}...")
                try:
                    stype = next((s["set_type"] for s in all_sets_data["data"] if s["code"].upper() == code), None)
                    if stype is None:
                        stype = "unknown"

                    cards = fetch_cards_for_set(code, stype)
                    cached_data[code] = cards[code]
                    if not cards:
                        print(f"Set {code} appears to be empty (possibly unreleased).")

                except Exception as e:
                    print(f"Failed to fetch {code}: {e}")
                time.sleep(0.2)
        else:
            print("Cache is up to date...")

    with open(CACHE_PATH, "w") as f:
        json.dump(cached_data, f, indent=2)

    return cached_data


def build_set_dictionary():
    mtg_sets = {}
    sets = get_all_sets_with_types()

    for i, s in enumerate(sets, 1):
        code = s["code"]
        stype = s["set_type"]
        print(f"[{i}/{len(sets)}] Fetching {code} ({stype})...")

        try:
            fetched = fetch_cards_for_set(code, stype)
            mtg_sets.update(fetched)
        except Exception as e:
            print(f"Failed to fetch {code}: {e}")
        time.sleep(0.2)

    return mtg_sets


def get_all_sets_with_types():
    return [
        {"code": s["code"].upper(), "set_type": s["set_type"]}
        for s in all_sets_data["data"]
        if s["set_type"] in VALID_SET_TYPES
    ]


def fetch_set_name(set_code):
    code_upper = set_code.upper()
    for s in all_sets_data["data"]:
        if s["code"].upper() == code_upper:
            return s.get("name")
    return None


def identify_top_matching_sets(deck_cards, mtg_sets, top_n=10):
    deck_set = set(deck_cards)
    match_list = []

    for set_code, cards in mtg_sets.items():
        flat_cards = set()
        if isinstance(cards, dict):  # Commander sets with prefixes
            for sublist in cards.values():
                flat_cards.update(sublist)
        else:
            flat_cards = set(cards)

        matches = deck_set & flat_cards
        if matches:
            match_list.append((set_code, matches))

    match_list.sort(key=lambda x: len(x[1]), reverse=True)
    return match_list[:top_n]


def get_set_release_date(set_code):
    code_upper = set_code.upper()
    for s in all_sets_data["data"]:
        if s["code"].upper() == code_upper:
            return datetime.strptime(s.get("released_at", "1900-01-01"), "%Y-%m-%d")
    return datetime.strptime("1900-01-01", "%Y-%m-%d")


def find_minimal_covering_sets(cards_data: dict[str, list[str]] | list[str], deck_cards: set[str]) -> list[tuple[str, list[str]]]:
    """Greedy set cover: find smallest subset of sets covering all deck cards."""
    remaining = set(deck_cards)
    cover = []

    # Normalize cards_data to {key: list[str]} format
    if isinstance(cards_data, list):
        cards_data = {"flat": cards_data}

    all_sets = {key: set(cards) for key, cards in cards_data.items()}


    while remaining:
        # Pick the set that covers the most uncovered cards
        best_prefix = max(all_sets.items(), key=lambda item: len(item[1] & remaining))[0]
        covered = list(all_sets[best_prefix] & remaining)
        if not covered:
            break  # No progress can be made, exit to prevent infinite loop

        cover.append((best_prefix, covered))
        remaining -= set(covered)

        # Remove chosen set from candidates
        all_sets.pop(best_prefix)

    return cover



def find_commanders_for_prefix(flattened_sets: dict) -> dict:
    """
    Given a flattened dictionary like {"BRC-1": [cards], "BRC-2": [cards], ...},
    attempts to determine the likely commander name for each entry by scanning
    for legendary creatures or planeswalkers.

    Returns a dict mapping the flattened set key (e.g., "BRC-1") to the commander name.
    """
    commander_map = {}

    for subset_key, cards in flattened_sets.items():
        # Find cards that could be commanders
        candidates = [
            card for card in cards
            if "Legendary" in card and ("Creature" in card or "Planeswalker" in card)
        ]

        if not candidates:
            continue

        # If multiple candidates, choose the one that appears first alphabetically (fallback)
        commander_name = sorted(candidates)[0]

        commander_map[subset_key] = commander_name

    return commander_map





if __name__ == "__main__":

    get_mtg_data()
    out_str = ""

    # ==============================================
    deck = []

    with open(CARD_PATH, "r") as f:
        cards = f.readlines()
        for card in cards:
            card = card.strip()
            if card and card[0].isnumeric():
                card = ' '.join(card.split(' ')[1:])
            deck.append(card)

    # ==============================================

    print("Checking cache...")
    mtg_sets = load_mtg_sets()

    # ==============================================

    flattened_sets = {}

    for set_code, v in mtg_sets.items():
        if isinstance(v, list):
            flattened_sets[set_code] = v
            continue

        for prefix, cards in v.items():
            if not cards:
                continue

            flattened_sets[f"{set_code}-{prefix}"] = cards

    # ==============================================

    print("Loading commander cache...")
    commanders_cache = load_commander_cache()

    updated_names = find_commanders_for_prefix(flattened_sets)
    commanders_cache.update(updated_names)

    save_commander_cache(commanders_cache)

    # ==============================================

    # Find top matching sets/subsets by card matches
    top_matches = identify_top_matching_sets(deck, flattened_sets, top_n=10)

    for key, matching_cards in top_matches:        
        if '-' in key:
            # Commander Subset
            set_code, prefix = key.split('-', 1)
            set_name = fetch_set_name(set_code) or "Unknown Set"
            commander_name = commanders_cache.get(key)
            display_key = key
            if commander_name:
                display_key += f" ({commander_name})"

        else:
            # Normal Set
            set_name = fetch_set_name(key) or "Unknown Set"
            display_key = set_code

        out_str += f"[{display_key}] {set_name} - {len(matching_cards)} cards\n"
        for card in sorted(matching_cards):
            out_str += f" - {card}\n"

    # Print it out all at once
    print()
    print("=" * 35)
    print("[Top 10 Sets by Deck Card Matches]")
    print("=" * 35)
    print(out_str)

    # ==============================================

    print()
    print("=" * 35)
    print("[Optimal Sets for Deck Completion]")
    print("=" * 35)

    # Find minimal cover sets to cover deck cards from flattened sets
    minimal_sets = find_minimal_covering_sets(flattened_sets, set(deck))

    # Print minimal cover sets
    for prefix_key, matched_cards in minimal_sets:
        if '-' in prefix_key:
            set_code, prefix = prefix_key.split('-', 1)
            set_name = fetch_set_name(set_code) or "Unknown Set"
            commander_name = commanders_cache.get(prefix_key)
            display_key = prefix_key
            if commander_name:
                display_key += f" ({commander_name})"
        else:
            set_code = prefix_key
            set_name = fetch_set_name(set_code) or "Unknown Set"
            display_key = set_code

        print(f"[{display_key}] {set_name} - {len(matched_cards)} cards")
        for card in sorted(matched_cards):
            print(f" - {card}")
