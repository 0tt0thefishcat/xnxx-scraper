from sqlite3 import connect
from threading import Lock
from typing import List, Optional

from common import VideoData


class Database:
    def __init__(self, db_path: str):
        self.conn = connect(db_path, check_same_thread=False)
        self.cursor = self.conn.cursor()
        self.lock = Lock()
        self._setup()

    def _setup(self):
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        try:
            with open("up.sql", "r", encoding="utf-8") as f:
                self.cursor.executescript(f.read())
            self.conn.commit()
        except FileNotFoundError:
            pass

    def get_or_create_video(self, title: str, url: str, date: str, actress: Optional[str], id_string: str, downloaded: bool, thumbnail_url: str):
        with self.lock:
            self.cursor.execute("SELECT id FROM videos WHERE url = ?", (url,))
            row = self.cursor.fetchone()
            if row:
                return row[0]
            self.cursor.execute(
                "INSERT INTO videos (title, url, date, actress, id_string, downloaded, thumbnail_url) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (title, url, date, actress, id_string, int(downloaded), thumbnail_url),
            )
            self.conn.commit()
            return self.cursor.lastrowid

    def get_or_create_tag(self, tag: str) -> int:
        with self.lock:
            self.cursor.execute("SELECT id FROM tags WHERE tag = ?", (tag,))
            row = self.cursor.fetchone()
            if row:
                return row[0]
            self.cursor.execute("INSERT INTO tags (tag) VALUES (?)", (tag,))
            self.conn.commit()
            return self.cursor.lastrowid

    def link_video_tag(self, video_id: int, tag_id: int):
        with self.lock:
            self.cursor.execute(
                "INSERT OR IGNORE INTO video_tags (video_id, tag_id) VALUES (?, ?)",
                (video_id, tag_id),
            )
            self.conn.commit()

    def video_exists(self, identifier: str) -> bool:
        with self.lock:
            if "://" in identifier:
                self.cursor.execute("SELECT 1 FROM videos WHERE url = ? LIMIT 1", (identifier,))
            else:
                like = f"%/video-{identifier}/%"
                self.cursor.execute("SELECT 1 FROM videos WHERE url LIKE ? LIMIT 1", (like,))
            return self.cursor.fetchone() is not None
        
    def mark_video_downloaded(self, video_id: str):
        with self.lock:
            self.cursor.execute(
                "UPDATE videos SET downloaded = 1 WHERE id_string = ?",
                (video_id,)
            )
            self.conn.commit()

    def get_all_video_id_strings(self) -> List[str]:
        with self.lock:
            self.cursor.execute(
                "SELECT id_string FROM videos"
            )
            return [row[0] for row in self.cursor.fetchall()]
        
    def get_videos_batch(self, offset: int = 0, limit: int = 100) -> List[VideoData]:
        """Get videos in batches for better performance with large datasets."""
        videos = []
        with self.lock:
            self.cursor.execute("""
                SELECT 
                    v.title, 
                    v.url, 
                    v.date, 
                    v.actress, 
                    v.id_string, 
                    v.downloaded, 
                    v.thumbnail_url,
                    GROUP_CONCAT(t.tag, ', ') as tags
                FROM videos v
                LEFT JOIN video_tags vt ON v.id = vt.video_id
                LEFT JOIN tags t ON vt.tag_id = t.id
                GROUP BY v.id
                ORDER BY v.date DESC
                LIMIT ? OFFSET ?
            """, (limit, offset))
            
            rows = self.cursor.fetchall()
            for row in rows:
                video = VideoData(row[4], row[1])  # video_id, link
                video.title = row[0]
                video.link = row[1]
                video.downloaded = bool(row[5])
                video.thumbnail_url = row[6]
                video.actress = row[3]
                # Parse tags from the joined result
                video.tags = [tag.strip() for tag in row[7].split(',')] if row[7] else []
                videos.append(video)
        return videos

    def get_all_videos_fast(self, limit: int = None) -> List[VideoData]:
        """Get all videos without tags for maximum performance."""
        videos = []
        with self.lock:
            if limit:
                self.cursor.execute("""
                    SELECT title, url, date, actress, id_string, downloaded, thumbnail_url
                    FROM videos 
                    ORDER BY date DESC 
                    LIMIT ?
                """, (limit,))
            else:
                self.cursor.execute("""
                    SELECT title, url, date, actress, id_string, downloaded, thumbnail_url
                    FROM videos 
                    ORDER BY date DESC
                """)
            
            for row in self.cursor.fetchall():
                video = VideoData(row[4], row[1])  # video_id, link
                video.title = row[0]
                video.link = row[1]
                video.downloaded = bool(row[5])
                video.thumbnail_url = row[6]
                video.actress = row[3]
                video.tags = []  # No tags for speed
                videos.append(video)
        
        return videos

    def get_all_videos(self, limit: int = None) -> List[VideoData]:
        """Get all videos with optimized queries for better performance."""
        videos = []
        with self.lock:
            # First, get all videos without tags (much faster)
            if limit:
                self.cursor.execute("""
                    SELECT title, url, date, actress, id_string, downloaded, thumbnail_url
                    FROM videos 
                    ORDER BY date DESC 
                    LIMIT ?
                """, (limit,))
            else:
                self.cursor.execute("""
                    SELECT title, url, date, actress, id_string, downloaded, thumbnail_url
                    FROM videos 
                    ORDER BY date DESC
                """)
            
            video_rows = self.cursor.fetchall()
            
            # Get all video IDs for batch tag lookup
            video_ids = [row[4] for row in video_rows]  # id_string values
            
            if video_ids:
                # Batch fetch all tags for all videos in one query
                placeholders = ','.join(['?' for _ in video_ids])
                self.cursor.execute(f"""
                    SELECT vt.video_id, t.tag
                    FROM video_tags vt
                    JOIN tags t ON vt.tag_id = t.id
                    WHERE vt.video_id IN (
                        SELECT id FROM videos WHERE id_string IN ({placeholders})
                    )
                    ORDER BY vt.video_id
                """, video_ids)
                
                # Group tags by video_id
                tags_by_video = {}
                for video_id, tag in self.cursor.fetchall():
                    if video_id not in tags_by_video:
                        tags_by_video[video_id] = []
                    tags_by_video[video_id].append(tag)
                
                # Get video ID mapping for tags
                self.cursor.execute(f"""
                    SELECT id, id_string FROM videos WHERE id_string IN ({placeholders})
                """, video_ids)
                id_mapping = {row[1]: row[0] for row in self.cursor.fetchall()}
            
            # Build video objects
            for row in video_rows:
                video = VideoData(row[4], row[1])  # video_id, link
                video.title = row[0]
                video.link = row[1]
                video.downloaded = bool(row[5])
                video.thumbnail_url = row[6]
                video.actress = row[3]
                
                # Get tags from batch result
                if video_ids and row[4] in id_mapping:
                    video_id = id_mapping[row[4]]
                    video.tags = tags_by_video.get(video_id, [])
                else:
                    video.tags = []
                
                videos.append(video)
        
        return videos
    
    def update_video_thumbnail(self, video_link: str, thumbnail_link: str):
        with self.lock:
            self.cursor.execute(
                "UPDATE videos SET thumbnail_url = ? WHERE url = ?",
                (thumbnail_link, video_link)
            )
            self.conn.commit()
        
    def close(self):
        try:
            self.conn.close()
        except Exception:
            pass
        