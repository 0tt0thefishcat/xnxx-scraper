from datetime import datetime
from typing import Optional, List
from re import compile

HLS_REGEX = compile(r"tml5player\.setVideoHLS\('(.*)'\);")
STREAMS_REGEX = compile(r"(hls-(\d+)p-\w+).m3u8")
VIDEO_REGEX = compile(r"/video-(\w+)/(\w+)")
TAG_REGEX = compile(r"\"/search/(\w+)\"")
VIDEO_TAG_REGEX = compile(r"is-keyword\"\shref=\"/search/([\w+]+)\">")
ACTRESS_REGEX = compile(r"is-pornstar\"\shref=\"/search/([\w+]+)\">")
TITLE_REGEX = compile(r"<title>([\w\s\.,\"'\&;-]+)</title>")
THUMBNAIL_REGEX = compile(r"html5player\.setThumbUrl\(['\"](https:\/\/[\w\-\.\/]+)['\"]\);")


def log_message(message: str):
    with open("log.txt", "a") as file:
        file.write(message+"\n")


class Stats:
    _videos_found: int
    _tags_found: int
    _requests: int
    _videos_processed: int
    _errors: int
    _downloads_started: int
    _downloads_completed: int

    def __init__(self) -> None:
        self._videos_found = 0
        self._tags_found = 0
        self._requests = 0
        self._videos_processed = 0
        self._errors = 0
        self._downloads_started = 0
        self._downloads_completed = 0

    @property
    def videos_found(self) -> int:
        return self._videos_found
    
    @videos_found.setter
    def videos_found(self, value):
        if value > 0:
            self._videos_found += value

    @property 
    def tags_found(self) -> int:
        return self._tags_found
    
    @tags_found.setter
    def tags_found(self, value):
        if value > 0:
            self._tags_found += value
    
    @property
    def requests(self) -> int:
        return self._requests

    @requests.setter
    def requests(self, value):
        if value > 0:
            self._requests += value

    @property
    def videos_processed(self) -> int:
        return self._videos_processed
    
    @videos_processed.setter
    def videos_processed(self, value):
        if value > 0:
            self._videos_processed += value

    @property
    def errors(self) -> int:
        return self._errors
    
    @errors.setter
    def errors(self, value):
        if value > 0:
            self._errors += value

    @property
    def downloads_started(self) -> int:
        return self._downloads_started
    
    @downloads_started.setter
    def downloads_started(self, value):
        if value > 0:
            self._downloads_started += value

    @property
    def downloads_completed(self) -> int:
        return self._downloads_completed
    
    @downloads_completed.setter
    def downloads_completed(self, value):
        if value > 0:
            self._downloads_completed += value

    def get_summary(self) -> str:
        return f"Videos: {self._videos_found} found, {self._videos_processed} processed | Tags: {self._tags_found} | Requests: {self._requests} | Downloads: {self._downloads_started} started, {self._downloads_completed} completed | Errors: {self._errors}"

    def reset(self):
        self._videos_found = 0
        self._tags_found = 0
        self._requests = 0
        self._videos_processed = 0
        self._errors = 0
        self._downloads_started = 0
        self._downloads_completed = 0

    def export_to_file(self, filename: str = "stats.txt"):
        with open(filename, "w") as f:
            f.write(f"=== Scraping Stats ===\n")
            f.write(f"Timestamp: {datetime.utcnow().isoformat()}\n")
            f.write(f"Videos found: {self._videos_found}\n")
            f.write(f"Videos processed: {self._videos_processed}\n")
            f.write(f"Tags found: {self._tags_found}\n")
            f.write(f"Total requests: {self._requests}\n")
            f.write(f"Downloads started: {self._downloads_started}\n")
            f.write(f"Downloads completed: {self._downloads_completed}\n")
            f.write(f"Errors encountered: {self._errors}\n")
            f.write(f"Success rate: {(self._downloads_completed / max(self._downloads_started, 1)) * 100:.1f}%\n")


class VideoData:
    title: str
    actress: Optional[str] = None
    tags: List[str]
    video_id: str
    link: str
    downloaded: bool = False
    thumbnail_url: str

    def __init__(self, video_id: str, link: str) -> None:
        self.video_id = video_id
        self.link = link

    def scrape_video_data(self, body: str):
        self.tags = VIDEO_TAG_REGEX.findall(body)
        actress_list = ACTRESS_REGEX.findall(body)
        self.actress = actress_list[0] if actress_list and len(actress_list) > 0 else None
        try:
            self.title = TITLE_REGEX.findall(body)[0]
        except IndexError:
            log_message(f"failed to scrape title for {self.video_id}")
            self.title = "unresolvable"
        # input(body)
        try:
            self.thumbnail_url = THUMBNAIL_REGEX.findall(body)[0]
        except IndexError:
            log_message(f"failed to scrape thumbnail for {self.video_id}")
            self.thumbnail_url = ""

    def __str__(self) -> str:
        return f"{self.title} - {'#'.join([t for t in self.tags])} - {self.video_id}"
