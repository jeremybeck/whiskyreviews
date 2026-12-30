#!/usr/bin/env python3
"""List MongoDB databases and collections accessible with project credentials.

Required environment variables:
    whiskeydb_admin
    whiskeydb_pwd
    whiskeydb_url
"""

from __future__ import annotations

import os
import sys
from urllib.parse import quote_plus

import certifi
from pymongo import MongoClient
from pymongo.errors import PyMongoError


def required(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def mongodb_uri() -> str:
    username = quote_plus(required("whiskeydb_admin"))
    password = quote_plus(required("whiskeydb_pwd"))
    host = required("whiskeydb_url")
    return f"mongodb+srv://{username}:{password}@{host}/?retryWrites=true&w=majority&appName=WhiskeyRecommender"


def main() -> int:
    try:
        client = MongoClient(mongodb_uri(), tls=True, tlsCAFile=certifi.where(), serverSelectionTimeoutMS=10_000)
        client.admin.command("ping")
        print("Connected successfully.\n")

        candidates: list[tuple[str, str, int]] = []
        for database_name in sorted(client.list_database_names()):
            database = client[database_name]
            collections = sorted(database.list_collection_names())
            print(f"{database_name}:")
            for collection_name in collections:
                collection = database[collection_name]
                count = collection.estimated_document_count()
                print(f"  - {collection_name} ({count:,} estimated documents)")
                normalized = collection_name.lower()
                if any(term in normalized for term in ("submission", "review", "parsed", "whisk")):
                    candidates.append((database_name, collection_name, count))
            print()

        if candidates:
            print("Likely review-related collections:")
            for database_name, collection_name, count in candidates:
                print(f"  {database_name}.{collection_name} ({count:,} estimated documents)")
            print("\nUse the collection containing raw `selftext` or `first_comment` fields as the source collection.")
        else:
            print("No collection names matched the review-related heuristics.")
        return 0
    except (PyMongoError, RuntimeError) as error:
        print(f"Connection failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
