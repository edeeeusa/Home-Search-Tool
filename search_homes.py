#!/usr/bin/env python3.13
"""
House Search Tool — Compass Real Estate
Searches Zillow and Redfin for matching listings.
Usage: python3 search_homes.py '<JSON criteria>'
"""

import sys
import json
import os
from dotenv import load_dotenv

load_dotenv()

DEFAULT_LOCATION = os.getenv("DEFAULT_LOCATION", "Denver, CO")

# Keyword synonyms for soft features (things found in listing descriptions)
FEATURE_KEYWORDS = {
    "main floor master":   ["main floor master", "main level master", "master on main",
                            "primary on main", "primary suite on main", "main floor primary",
                            "main level primary", "main-floor master", "main-level master"],
    "finished basement":   ["finished basement", "fully finished basement", "finished lower level",
                            "finished rec room", "finished family room in basement"],
    "mountain views":      ["mountain view", "mountain views", "views of the mountains",
                            "mountain vistas", "rocky mountain view"],
    "open floor plan":     ["open floor plan", "open concept", "open layout", "great room"],
    "chef kitchen":        ["chef kitchen", "chef's kitchen", "gourmet kitchen",
                            "professional kitchen", "high-end kitchen"],
    "pool":                ["swimming pool", "private pool", "outdoor pool", "in-ground pool"],
    "hot tub":             ["hot tub", "spa", "jacuzzi", "whirlpool"],
    "fireplace":           ["fireplace", "fire place", "gas fireplace", "wood burning fireplace"],
    "home office":         ["home office", "office space", "dedicated office", "study room"],
    "3 car garage":        ["3-car garage", "3 car garage", "triple garage",
                            "three car garage", "three-car garage"],
    "2 car garage":        ["2-car garage", "2 car garage", "double garage", "two car garage"],
    "walk-in closet":      ["walk-in closet", "walk in closet", "large closet"],
    "hardwood floors":     ["hardwood floor", "hardwood floors", "wood floors", "hardwoods"],
    "updated kitchen":     ["updated kitchen", "renovated kitchen", "remodeled kitchen",
                            "new kitchen", "modern kitchen"],
}


def search_homes(criteria: dict) -> list:
    try:
        from homeharvest import scrape_property
    except ImportError:
        print("ERROR: homeharvest not installed.")
        print("Fix: pip3 install homeharvest")
        sys.exit(1)

    location = criteria.get("location", DEFAULT_LOCATION)

    kwargs = {
        "location": location,
        "listing_type": "for_sale",
        "past_days": 90,
    }

    if criteria.get("beds_min"):   kwargs["beds_min"]   = int(criteria["beds_min"])
    if criteria.get("beds_max"):   kwargs["beds_max"]   = int(criteria["beds_max"])
    if criteria.get("baths_min"):  kwargs["baths_min"]  = float(criteria["baths_min"])
    if criteria.get("price_min"):  kwargs["price_min"]  = int(criteria["price_min"])
    if criteria.get("price_max"):  kwargs["price_max"]  = int(criteria["price_max"])
    if criteria.get("sqft_min"):   kwargs["sqft_min"]   = int(criteria["sqft_min"])

    prop_type_map = {
        "house":       "single_family",
        "single_family": "single_family",
        "condo":       "condo",
        "townhouse":   "townhouse",
        "townhome":    "townhouse",
        "multi_family": "multi_family",
        "land":        "land",
    }
    if criteria.get("property_type"):
        pt = criteria["property_type"].lower()
        mapped = prop_type_map.get(pt)
        if mapped:
            kwargs["property_type"] = [mapped]

    try:
        df = scrape_property(**kwargs)
    except Exception as e:
        print(f"ERROR: Search failed — {e}")
        sys.exit(1)

    if df is None or df.empty:
        return []

    listings = df.to_dict("records")

    # Score and filter by soft features if any were requested
    soft_features = criteria.get("soft_features", [])
    if soft_features:
        listings = score_by_soft_features(listings, soft_features)

    max_results = int(criteria.get("max_results", 15))
    return listings[:max_results]


def score_by_soft_features(listings: list, soft_features: list) -> list:
    """
    Score each listing by how many soft features appear in its description.
    Listings with more matches are sorted to the top.
    """
    for listing in listings:
        text = " ".join([
            str(listing.get("description", "") or ""),
            str(listing.get("text", "") or ""),
        ]).lower()

        score = 0
        matched = []

        for feature in soft_features:
            feature_lower = feature.lower().strip()

            # Direct match
            if feature_lower in text:
                score += 1
                matched.append(feature)
                continue

            # Synonym match
            for synonym in FEATURE_KEYWORDS.get(feature_lower, []):
                if synonym in text:
                    score += 1
                    matched.append(feature)
                    break

        listing["_score"]   = score
        listing["_matched"] = matched

    # Sort: most feature matches first, then by price ascending
    listings.sort(key=lambda x: (-x.get("_score", 0), x.get("list_price") or 0))
    return listings


def format_listing(listing: dict, index: int) -> str:
    address  = listing.get("street", "") or ""
    city     = listing.get("city", "") or ""
    state    = listing.get("state", "") or ""
    zip_code = listing.get("zip_code", "") or ""
    full_address = f"{address}, {city}, {state} {zip_code}".strip(", ")

    price    = listing.get("list_price")
    price_str = f"${price:,.0f}" if price else "Price not listed"

    beds  = listing.get("beds")
    baths = listing.get("full_baths")
    sqft  = listing.get("sqft")
    year  = listing.get("year_built")
    garage = listing.get("garage")

    details = []
    if beds:   details.append(f"{int(beds)} bed")
    if baths:  details.append(f"{int(baths)} bath")
    if sqft:   details.append(f"{int(sqft):,} sqft")
    if year:   details.append(f"built {int(year)}")
    if garage: details.append(f"{int(garage)}-car garage")

    url = listing.get("property_url", "") or ""

    matched = listing.get("_matched", [])
    match_line = f"  Matched: {', '.join(matched)}" if matched else ""

    description = listing.get("description", "") or listing.get("text", "") or ""
    snippet = (description[:220] + "...") if len(description) > 220 else description

    lines = [
        f"\n{'─'*58}",
        f"  #{index + 1}  {full_address}",
        f"  Price: {price_str}",
        f"  {' | '.join(details)}" if details else "",
        match_line,
        f"  {snippet}" if snippet else "",
        f"  → {url}" if url else "",
    ]
    return "\n".join(l for l in lines if l)


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 search_homes.py '<JSON criteria>'")
        print()
        print("Example:")
        print('  python3 search_homes.py \'{"beds_min": 3, "price_max": 900000}\'')
        sys.exit(1)

    try:
        criteria = json.loads(sys.argv[1])
    except json.JSONDecodeError as e:
        print(f"ERROR: Couldn't read search criteria — {e}")
        sys.exit(1)

    location = criteria.get("location", DEFAULT_LOCATION)
    print(f"\nSearching in: {location}")

    filters = []
    if criteria.get("beds_min"):  filters.append(f"{criteria['beds_min']}+ beds")
    if criteria.get("baths_min"): filters.append(f"{criteria['baths_min']}+ baths")
    if criteria.get("price_min"): filters.append(f"${int(criteria['price_min']):,}+")
    if criteria.get("price_max"): filters.append(f"under ${int(criteria['price_max']):,}")
    if criteria.get("soft_features"):
        filters.append(f"features: {', '.join(criteria['soft_features'])}")

    if filters:
        print(f"Filters:  {' | '.join(filters)}")
    print("Searching Zillow and Redfin...\n")

    listings = search_homes(criteria)

    if not listings:
        print("No listings found matching those criteria.")
        print("Try broadening the search — wider price range, fewer beds, or a larger area.")
        return

    print(f"Found {len(listings)} listing(s):\n")
    for i, listing in enumerate(listings):
        print(format_listing(listing, i))

    print(f"\n{'─'*58}")
    print(f"Total: {len(listings)} listings  |  Area: {location}")
    print("To refine, just describe what to change and run /search-homes again.")


if __name__ == "__main__":
    main()
