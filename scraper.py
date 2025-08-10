from typing import Optional, Tuple, List
from os import mkdir
from os.path import exists
from datetime import datetime

from aiohttp import ClientSession
from asyncio import gather, run, Queue

from join_video import join_video
from database import Database
from common import log_message, VideoData, HLS_REGEX, STREAMS_REGEX, VIDEO_REGEX, TAG_REGEX, THUMBNAIL_REGEX


async def load_chunk(url: str, session: ClientSession, video: str, filename: str = None, stats=None):
    try:
        async with session.get(url) as response:
            response.raise_for_status()
            body = await response.read()
            
            if stats:
                stats.requests = 1
            
            if filename:
                file_path = f"../output/{video}/{filename}"
                with open(file_path, 'wb') as f:
                    f.write(body)
            
            return body
    except Exception as e:
        if stats:
            stats.errors = 1
        log_message(f"Error loading chunk {url}: {e}")
        raise


async def stream_video(base_url: str, video: str, stats=None):
    async with ClientSession() as session:
        chunk_no = 1

        if not exists(f"../output/{video}"):
            mkdir(f"../output/{video}")

        while True:
            file_name = f"{chunk_no}.ts"
            try:
                await load_chunk(base_url + file_name, session, video, file_name, stats)
                chunk_no += 1
            except Exception as e:
                if stats:
                    stats.errors = 1
                log_message(f"{e} streaming {base_url}")
                break

    if not exists("../joined"):
        mkdir("../joined")
    
    try:
        join_video(f"../output/{video}", f"../joined/{video}.mp4")
        if stats:
            stats.downloads_completed = 1
    except Exception as e:
        if stats:
            stats.errors = 1
        log_message(f"Failed to join video {video}: {e}")


def insert_video_details(db: Database, video_data: VideoData, stats=None):
    date_str = datetime.utcnow().isoformat()
    video_id = db.get_or_create_video(
        title=video_data.title, 
        url=video_data.link, 
        date=date_str,
        actress=video_data.actress or "",
        id_string=video_data.video_id,
        downloaded=video_data.downloaded,
        thumbnail_url=video_data.thumbnail_url
    )
    
    if stats:
        stats.videos_found = 1
    
    for tag in video_data.tags:
        tag_id = db.get_or_create_tag(tag)
        db.link_video_tag(video_id, tag_id)
        if stats:
            stats.tags_found = 1


async def process_video(session: ClientSession, url: str, title: str, video_id_string: str, db: Database, download: bool = True, stats=None):
    if stats:
        stats.videos_processed = 1
    
    async with session.get(url) as response:
        body = await response.text()
    
    if stats:
        stats.requests = 1
    
    video_data = VideoData(video_id_string, url)
    video_data.scrape_video_data(body)
    insert_video_details(db, video_data, stats)

    if not download:
        return

    if stats:
        stats.downloads_started = 1

    m3u8 = HLS_REGEX.findall(body)[0]
    async with session.get(m3u8) as response:
        body = await response.text()
    
    if stats:
        stats.requests = 1
    
    base_url = m3u8.replace(m3u8.split("/")[-1], "")

    max_res = 0
    file = ""
    for stream in STREAMS_REGEX.findall(body):
        res = int(stream[1])
        if res > max_res:
            max_res = res
            file = stream[0]

    stream_url = base_url + file

    await stream_video(stream_url, title, stats)


async def video_worker(session: ClientSession, video_queue: Queue[Tuple[str, str]], db: Database, download: bool, stats=None):
    while not video_queue.empty():
        video_id, title = await video_queue.get()
        url = f"https://www.xnxx.com/video-{video_id}/{title}"
        try:
            await process_video(session, url, title, video_id, db, download, stats)
            
            # Display progress every 5 videos
            if stats and stats.videos_processed % 5 == 0:
                print(f"\rProcessed {stats.videos_processed} videos - {stats.get_summary()}", end="", flush=True)
                
        except Exception as ex:
            if stats:
                stats.errors = 1
            log_message(f"{ex} processing {video_id}")
            await video_queue.put((video_id, title))


async def search(session: ClientSession, term: str, threads: int, db: Database, page: Optional[int] = None, download: bool = False, retry: int = 0, stats=None):
    url = f"https://www.xnxx.com/search/{term}/"
    if page is not None:
        url += str(page)
    
    video_queue = Queue()
    
    try:
        async with session.get(url) as resp:
            body = await resp.text()
    except Exception as ex:
        if stats:
            stats.errors = 1
        log_message(f"{ex} getting {url} retry {retry}")
        if retry > 3:
            return
        return await search(session, term, threads, db, page, download, retry + 1, stats)

    if stats:
        stats.requests = 1

    videos = VIDEO_REGEX.findall(body)
    t = set()
    for video in videos:
        if not db.video_exists(video[0]) and video[0] not in t:
            t.add(video[0])
            await video_queue.put(video)

    await gather(*[video_worker(session, video_queue, db, download, stats) for _ in range(threads)])


async def search_pages(session: ClientSession, threads: int, db: Database, search_terms: List[str], download: bool = True, stats=None):
    for i in range(500):
        page = i if i != 0 else None

        for term in search_terms:
            await search(session, term, threads, db, page, download, stats=stats)
            
            # Display progress every 10 pages
            if stats and i % 10 == 0:
                print(f"\rPage {i}, Term: {term} - {stats.get_summary()}", end="", flush=True)


async def scrape_tags(session: ClientSession, stats=None) -> List[str]:
    async with session.get("https://www.xnxx.com/tags") as response:
        body = await response.text()

    if stats:
        stats.requests = 1

    return TAG_REGEX.findall(body)


async def thumbnail_scraper_worker(session: ClientSession, q: Queue[VideoData], db: Database):
    while not q.empty():
        video_data = await q.get()
        async with session.get(video_data.link) as response:
            body = await response.text()
        
        try:
            thumbnail = THUMBNAIL_REGEX.findall(body)[0]
            db.update_video_thumbnail(video_data.link, thumbnail)
            print(thumbnail)
        except IndexError:
            continue


async def get_thumbnails(db: Database):
    async with ClientSession() as session:
        q = Queue()
        for video in db.get_all_videos_fast():
            if video.thumbnail_url is None or video.thumbnail_url == "":
                await q.put(video)

        await gather(*[thumbnail_scraper_worker(session, q, db) for _ in range(5000)])


if __name__ == "__main__":
    print("hi")
    run(get_thumbnails(Database("scraper.db")))