from aiohttp import ClientSession
from asyncio import run
from typing import List
from random import shuffle

from scraper import search_pages, scrape_tags
from database import Database
from common import Stats


def load_search_terms():
    try:
        with open("search.txt", "r") as f:
            return f.read().splitlines()
    except FileNotFoundError:
        print("Warning: search.txt not found. Creating empty list.")
        return []


async def display_progress(stats: Stats):
    print(f"\rProgress: {stats.get_summary()}", end="", flush=True)


async def gather_videos(session: ClientSession, db: Database, search_terms: List[str], stats: Stats):
    threads = int(input("threads >"))
    print("Starting video gathering...")
    await search_pages(
        session=session, 
        threads=threads, 
        db=db, 
        search_terms=search_terms,
        download=False,
        stats=stats
    )


async def mass_download(session: ClientSession, db: Database, search_terms: List[str], stats: Stats):
    threads = int(input("threads >"))
    print("Starting mass download...")
    await search_pages(
        session=session, 
        threads=threads, 
        db=db, 
        search_terms=search_terms,
        download=True,
        stats=stats
    )


async def main():
    db = Database("scraper.db")
    stats = Stats()

    async with ClientSession() as session:
        if input("1. custom tags\n2. mass download") == "1":
            input("enter search terms in tags.txt")
            with open("search.txt", "r") as file:
                tags = file.read().splitlines()
        else:
            tags = await scrape_tags(session, stats)
            shuffle(tags)
    
        chosen_function = input("1. scrape video data\n2. download videos")

        if chosen_function == "1":
            await gather_videos(session, db, tags, stats)
        elif chosen_function == "2":
            await mass_download(session, db, tags, stats)
        
        print(f"\n=== Final Stats ===")
        print(stats.get_summary())
        
        # Export stats to file
        stats.export_to_file()
        print(f"\nStats exported to stats.txt")
    
    db.close()


if __name__ == "__main__":
    run(main())