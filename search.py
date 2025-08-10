import sqlite3
from typing import List, Dict, Optional, Tuple
import re
from datetime import datetime


class VideoSearch:
    def __init__(self, db_path: str = "scraper.db"):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row  # Enable column access by name
        
    def close(self):
        self.conn.close()
        
    def __enter__(self):
        return self
        
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def simple_search(self, query: str, limit: int = 100) -> List[Dict]:
        """Simple text search across title, actress, and tags."""
        if not query.strip():
            return []
            
        sql = """
        SELECT DISTINCT
            v.id,
            v.title,
            v.actress,
            v.url,
            v.date,
            v.downloaded,
            v.id_string,
            v.thumbnail_url,
            COALESCE(tag_list.tags, '') as tags
        FROM videos v
        LEFT JOIN (
            SELECT 
                vt.video_id,
                GROUP_CONCAT(t.tag, ', ') as tags
            FROM video_tags vt
            JOIN tags t ON vt.tag_id = t.id
            GROUP BY vt.video_id
        ) tag_list ON v.id = tag_list.video_id
        WHERE 
            LOWER(v.title) LIKE ? OR
            LOWER(v.actress) LIKE ? OR
            v.id IN (
                SELECT DISTINCT vt2.video_id 
                FROM video_tags vt2 
                JOIN tags t2 ON vt2.tag_id = t2.id 
                WHERE LOWER(t2.tag) LIKE ?
            )
        ORDER BY v.downloaded DESC, v.date DESC
        LIMIT ?
        """
        
        search_term = f"%{query.lower()}%"
        params = [search_term, search_term, search_term, limit]
        
        cursor = self.conn.cursor()
        cursor.execute(sql, params)
        rows = cursor.fetchall()
        
        return [dict(row) for row in rows]

    def search_videos(self, query: str, limit: int = 100, offset: int = 0) -> List[Dict]:
        """
        Search videos with comprehensive query parsing.
        Quoted terms must be present in video tags.
        Non-quoted terms are optional but boost relevance.
        """
        # Parse query for quoted and non-quoted terms
        quoted_terms, unquoted_terms = self._parse_query(query)
        
        if not quoted_terms and not unquoted_terms:
            return []
            
        # Build the search query
        sql, params = self._build_search_query(quoted_terms, unquoted_terms)
        
        # Add pagination
        sql += " LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        
        cursor = self.conn.cursor()
        cursor.execute(sql, params)
        rows = cursor.fetchall()
        
        return [dict(row) for row in rows]
    
    def _parse_query(self, query: str) -> Tuple[List[str], List[str]]:
        """Parse query into quoted and unquoted terms."""
        quoted_terms = []
        unquoted_terms = []
        
        # Find all quoted terms
        quoted_matches = re.findall(r'"([^"]+)"', query)
        quoted_terms = [term.strip().lower() for term in quoted_matches]
        
        # Remove quoted terms from query and split remaining into unquoted terms
        remaining_query = re.sub(r'"[^"]*"', '', query).strip()
        if remaining_query:
            unquoted_terms = [term.strip().lower() for term in remaining_query.split() if term.strip()]
            
        return quoted_terms, unquoted_terms
    
    def _build_search_query(self, quoted_terms: List[str], unquoted_terms: List[str]) -> Tuple[str, List]:
        """Build SQL query based on search terms."""
        params = []
        
        # Base query - use subquery to get distinct tags first
        sql = """
        SELECT 
            v.id,
            v.title,
            v.actress,
            v.url,
            v.date,
            v.downloaded,
            v.id_string,
            v.thumbnail_url,
            COALESCE(tag_list.tags, '') as tags,
            COALESCE(tag_list.tag_count, 0) as tag_count
        FROM videos v
        LEFT JOIN (
            SELECT 
                vt.video_id,
                GROUP_CONCAT(t.tag, ', ') as tags,
                COUNT(t.tag) as tag_count
            FROM video_tags vt
            JOIN tags t ON vt.tag_id = t.id
            GROUP BY vt.video_id
        ) tag_list ON v.id = tag_list.video_id
        """
        
        # Build WHERE clause
        where_conditions = []
        
        # Handle quoted terms (required tag matches)
        if quoted_terms:
            quoted_placeholders = ','.join(['?' for _ in quoted_terms])
            where_conditions.append(f"""
                v.id IN (
                    SELECT DISTINCT v2.id 
                    FROM videos v2 
                    JOIN video_tags vt2 ON v2.id = vt2.video_id 
                    JOIN tags t2 ON vt2.tag_id = t2.id 
                    WHERE LOWER(t2.tag) IN ({quoted_placeholders})
                    GROUP BY v2.id 
                    HAVING COUNT(DISTINCT LOWER(t2.tag)) = {len(quoted_terms)}
                )
            """)
            params.extend(quoted_terms)
        
        # Handle unquoted terms (optional, boost relevance)
        if unquoted_terms:
            # Search in title, actress, and tags
            title_conditions = []
            actress_conditions = []
            
            for term in unquoted_terms:
                title_conditions.append("LOWER(v.title) LIKE ?")
                actress_conditions.append("LOWER(v.actress) LIKE ?")
                params.extend([f"%{term}%", f"%{term}%"])
            
            # For tag search, we need to check if any of the video's tags match
            if unquoted_terms:
                tag_conditions = []
                for term in unquoted_terms:
                    tag_conditions.append(f"""
                        v.id IN (
                            SELECT DISTINCT vt3.video_id 
                            FROM video_tags vt3 
                            JOIN tags t3 ON vt3.tag_id = t3.id 
                            WHERE LOWER(t3.tag) LIKE ?
                        )
                    """)
                    params.append(f"%{term}%")
                
                # Combine unquoted term conditions
                unquoted_where = f"""
                    (
                        ({' OR '.join(title_conditions)}) OR
                        ({' OR '.join(actress_conditions)}) OR
                        ({' OR '.join(tag_conditions)})
                    )
                """
                where_conditions.append(unquoted_where)
        
        # Add WHERE clause if we have conditions
        if where_conditions:
            sql += " WHERE " + " AND ".join(where_conditions)
        
        # Order by relevance
        sql += """
        ORDER BY 
            v.downloaded DESC,
            tag_count DESC,
            v.date DESC
        """
        
        return sql, params
    
    def search_by_tags(self, tags: List[str], require_all: bool = True, limit: int = 100) -> List[Dict]:
        """Search videos by specific tags."""
        if not tags:
            return []
            
        if require_all:
            # All tags must be present
            sql = """
            SELECT DISTINCT 
                v.id,
                v.title,
                v.actress,
                v.url,
                v.date,
                v.downloaded,
                v.id_string,
                v.thumbnail_url,
                COALESCE(tag_list.tags, '') as tags
            FROM videos v
            JOIN (
                SELECT 
                    vt2.video_id,
                    GROUP_CONCAT(t2.tag, ', ') as tags
                FROM video_tags vt2
                JOIN tags t2 ON vt2.tag_id = t2.id
                WHERE LOWER(t2.tag) IN ({})
                GROUP BY vt2.video_id
                HAVING COUNT(DISTINCT LOWER(t2.tag)) = {}
            ) tag_list ON v.id = tag_list.video_id
            ORDER BY v.date DESC
            LIMIT ?
            """.format(','.join(['?' for _ in tags]), len(tags))
        else:
            # Any tag can be present
            sql = """
            SELECT DISTINCT 
                v.id,
                v.title,
                v.actress,
                v.url,
                v.date,
                v.downloaded,
                v.id_string,
                v.thumbnail_url,
                COALESCE(tag_list.tags, '') as tags
            FROM videos v
            JOIN (
                SELECT 
                    vt2.video_id,
                    GROUP_CONCAT(t2.tag, ', ') as tags
                FROM video_tags vt2
                JOIN tags t2 ON vt2.tag_id = t2.id
                WHERE LOWER(t2.tag) IN ({})
                GROUP BY vt2.video_id
            ) tag_list ON v.id = tag_list.video_id
            ORDER BY v.date DESC
            LIMIT ?
            """.format(','.join(['?' for _ in tags]))
        
        params = [tag.lower() for tag in tags] + [limit]
        
        cursor = self.conn.cursor()
        cursor.execute(sql, params)
        rows = cursor.fetchall()
        
        return [dict(row) for row in rows]
    
    def search_by_actress(self, actress: str, limit: int = 100) -> List[Dict]:
        """Search videos by actress name."""
        sql = """
        SELECT 
            v.id,
            v.title,
            v.actress,
            v.url,
            v.date,
            v.downloaded,
            v.id_string,
            v.thumbnail_url,
            COALESCE(tag_list.tags, '') as tags
        FROM videos v
        LEFT JOIN (
            SELECT 
                vt.video_id,
                GROUP_CONCAT(t.tag, ', ') as tags
            FROM video_tags vt
            JOIN tags t ON vt.tag_id = t.id
            GROUP BY vt.video_id
        ) tag_list ON v.id = tag_list.video_id
        WHERE LOWER(v.actress) LIKE ?
        ORDER BY v.date DESC
        LIMIT ?
        """
        
        cursor = self.conn.cursor()
        cursor.execute(sql, [f"%{actress.lower()}%", limit])
        rows = cursor.fetchall()
        
        return [dict(row) for row in rows]
    
    def search_by_title(self, title: str, limit: int = 100) -> List[Dict]:
        """Search videos by title."""
        sql = """
        SELECT 
            v.id,
            v.title,
            v.actress,
            v.url,
            v.date,
            v.downloaded,
            v.id_string,
            v.thumbnail_url,
            COALESCE(tag_list.tags, '') as tags
        FROM videos v
        LEFT JOIN (
            SELECT 
                vt.video_id,
                GROUP_CONCAT(t.tag, ', ') as tags
            FROM video_tags vt
            JOIN tags t ON vt.tag_id = t.id
            GROUP BY vt.video_id
        ) tag_list ON v.id = tag_list.video_id
        WHERE LOWER(v.title) LIKE ?
        ORDER BY v.date DESC
        LIMIT ?
        """
        
        cursor = self.conn.cursor()
        cursor.execute(sql, [f"%{title.lower()}%", limit])
        rows = cursor.fetchall()
        
        return [dict(row) for row in rows]
    
    def get_downloaded_videos(self, limit: int = 100) -> List[Dict]:
        """Get all downloaded videos."""
        sql = """
        SELECT 
            v.id,
            v.title,
            v.actress,
            v.url,
            v.date,
            v.downloaded,
            v.id_string,
            v.thumbnail_url,
            COALESCE(tag_list.tags, '') as tags
        FROM videos v
        LEFT JOIN (
            SELECT 
                vt.video_id,
                GROUP_CONCAT(t.tag, ', ') as tags
            FROM video_tags vt
            JOIN tags t ON vt.tag_id = t.id
            GROUP BY vt.video_id
        ) tag_list ON v.id = tag_list.video_id
        WHERE v.downloaded = 1
        ORDER BY v.date DESC
        LIMIT ?
        """
        
        cursor = self.conn.cursor()
        cursor.execute(sql, [limit])
        rows = cursor.fetchall()
        
        return [dict(row) for row in rows]
    
    def get_recent_videos(self, days: int = 7, limit: int = 100) -> List[Dict]:
        """Get videos from the last N days."""
        sql = """
        SELECT 
            v.id,
            v.title,
            v.actress,
            v.url,
            v.date,
            v.downloaded,
            v.id_string,
            v.thumbnail_url,
            COALESCE(tag_list.tags, '') as tags
        FROM videos v
        LEFT JOIN (
            SELECT 
                vt.video_id,
                GROUP_CONCAT(t.tag, ', ') as tags
            FROM video_tags vt
            JOIN tags t ON vt.tag_id = t.id
            GROUP BY vt.video_id
        ) tag_list ON v.id = tag_list.video_id
        WHERE v.date >= date('now', '-{} days')
        ORDER BY v.date DESC
        LIMIT ?
        """.format(days)
        
        cursor = self.conn.cursor()
        cursor.execute(sql, [limit])
        rows = cursor.fetchall()
        
        return [dict(row) for row in rows]
    
    def get_all_tags(self) -> List[str]:
        """Get all available tags."""
        sql = "SELECT tag FROM tags ORDER BY tag"
        cursor = self.conn.cursor()
        cursor.execute(sql)
        return [row[0] for row in cursor.fetchall()]
    
    def get_tag_stats(self) -> List[Dict]:
        """Get statistics for all tags."""
        sql = """
        SELECT 
            t.tag,
            COUNT(vt.video_id) as video_count
        FROM tags t
        LEFT JOIN video_tags vt ON t.id = vt.tag_id
        GROUP BY t.id, t.tag
        ORDER BY video_count DESC
        """
        
        cursor = self.conn.cursor()
        cursor.execute(sql)
        rows = cursor.fetchall()
        
        return [dict(row) for row in rows]
    
    def get_actress_stats(self) -> List[Dict]:
        """Get statistics for all actresses."""
        sql = """
        SELECT 
            v.actress,
            COUNT(*) as video_count,
            SUM(v.downloaded) as downloaded_count
        FROM videos v
        WHERE v.actress IS NOT NULL AND v.actress != ''
        GROUP BY v.actress
        ORDER BY video_count DESC
        """
        
        cursor = self.conn.cursor()
        cursor.execute(sql)
        rows = cursor.fetchall()
        
        return [dict(row) for row in rows]


def main():
    """Interactive search interface."""
    with VideoSearch() as searcher:
        print("=== Video Database Search ===")
        print("Commands:")
        print("  search <query>     - Search with quoted/unquoted terms")
        print("  tags <tag1,tag2>   - Search by specific tags")
        print("  actress <name>     - Search by actress")
        print("  title <text>       - Search by title")
        print("  downloaded         - Show downloaded videos")
        print("  recent <days>      - Show recent videos")
        print("  all_tags           - Show all available tags")
        print("  tag_stats          - Show tag statistics")
        print("  actress_stats      - Show actress statistics")
        print("  quit               - Exit")
        print()
        
        while True:
            try:
                command = input("> ").strip()
                if not command:
                    continue
                    
                if command == "quit":
                    break
                elif command == "downloaded":
                    results = searcher.get_downloaded_videos()
                    print(f"Found {len(results)} downloaded videos")
                    for video in results[:10]:  # Show first 10
                        print(f"  {video['title']} - {video['actress']} ({video['tags']})")
                        
                elif command == "all_tags":
                    tags = searcher.get_all_tags()
                    print(f"Available tags ({len(tags)}):")
                    for tag in tags[:20]:  # Show first 20
                        print(f"  {tag}")
                        
                elif command == "tag_stats":
                    stats = searcher.get_tag_stats()
                    print("Tag statistics:")
                    for stat in stats[:15]:  # Show top 15
                        print(f"  {stat['tag']}: {stat['video_count']} videos")
                        
                elif command == "actress_stats":
                    stats = searcher.get_actress_stats()
                    print("Actress statistics:")
                    for stat in stats[:15]:  # Show top 15
                        print(f"  {stat['actress']}: {stat['video_count']} videos ({stat['downloaded_count']} downloaded)")
                        
                elif command.startswith("search "):
                    query = command[7:].strip()
                    if not query:
                        print("Please provide a search query")
                        continue
                        
                    # Check if query has quoted terms
                    if '"' in query:
                        # Use advanced search for quoted terms
                        results = searcher.search_videos(query, limit=20)
                    else:
                        # Use simple search for basic queries
                        results = searcher.simple_search(query, limit=20)
                        
                    print(f"Found {len(results)} videos for query: '{query}'")
                    for video in results[:10]:  # Show first 10
                        print(f"  {video['title']} - {video['actress']} ({video['tags']})")
                        
                elif command.startswith("tags "):
                    tags_str = command[5:].strip()
                    tags = [tag.strip() for tag in tags_str.split(",")]
                    results = searcher.search_by_tags(tags, require_all=True, limit=20)
                    print(f"Found {len(results)} videos with tags: {tags}")
                    for video in results[:10]:
                        print(f"  {video['title']} - {video['actress']} ({video['tags']})")
                        
                elif command.startswith("actress "):
                    actress = command[8:].strip()
                    results = searcher.search_by_actress(actress, limit=20)
                    print(f"Found {len(results)} videos for actress: '{actress}'")
                    for video in results[:10]:
                        print(f"  {video['title']} - {video['actress']} ({video['tags']})")
                        
                elif command.startswith("title "):
                    title = command[6:].strip()
                    results = searcher.search_by_title(title, limit=20)
                    print(f"Found {len(results)} videos with title: '{title}'")
                    for video in results[:10]:
                        print(f"  {video['title']} - {video['actress']} ({video['tags']})")
                        
                elif command.startswith("recent "):
                    try:
                        days = int(command[7:].strip())
                        results = searcher.get_recent_videos(days, limit=20)
                        print(f"Found {len(results)} videos from last {days} days")
                        for video in results[:10]:
                            print(f"  {video['title']} - {video['actress']} ({video['tags']})")
                    except ValueError:
                        print("Please specify number of days (e.g., 'recent 7')")
                        
                else:
                    print("Unknown command. Type 'help' for available commands.")
                    
            except KeyboardInterrupt:
                print("\nExiting...")
                break
            except Exception as e:
                print(f"Error: {e}")


if __name__ == "__main__":
    main() 