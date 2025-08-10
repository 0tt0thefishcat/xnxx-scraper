from flask import Flask, request, jsonify
from flask_cors import CORS
from search import VideoSearch
from datetime import datetime
import os

app = Flask(__name__)
CORS(app, origins=["*"])  # Allow all origins

@app.route('/api/search', methods=['POST'])
def api_search():
    """Search API endpoint."""
    try:
        data = request.get_json()
        if not data or 'query' not in data:
            return jsonify({'error': 'Query parameter is required'}), 400
        
        query = data.get('query', '').strip()
        limit = data.get('limit', 50)
        
        if not query:
            return jsonify({'error': 'Query cannot be empty'}), 400
        
        with VideoSearch() as searcher:
            # Check if query has quoted terms
            if '"' in query:
                # Use advanced search for quoted terms
                results = searcher.search_videos(query, limit=limit)
            else:
                # Use simple search for basic queries
                results = searcher.simple_search(query, limit=limit)
            
            return jsonify({
                'query': query,
                'results': results,
                'total_found': len(results)
            })
            
    except Exception as e:
        return jsonify({'error': f'Search error: {str(e)}'}), 500

@app.route('/api/search/<query>')
def api_search_get(query):
    """GET search endpoint for simple queries."""
    try:
        limit = request.args.get('limit', 50, type=int)
        
        with VideoSearch() as searcher:
            if '"' in query:
                results = searcher.search_videos(query, limit=limit)
            else:
                results = searcher.simple_search(query, limit=limit)
            
            return jsonify({
                'query': query,
                'results': results,
                'total_found': len(results)
            })
            
    except Exception as e:
        return jsonify({'error': f'Search error: {str(e)}'}), 500

@app.route('/api/stats')
def api_stats():
    """Get database statistics."""
    try:
        with VideoSearch() as searcher:
            # Get basic stats
            all_tags = searcher.get_all_tags()
            tag_stats = searcher.get_tag_stats()
            actress_stats = searcher.get_actress_stats()
            
            # Count total videos and downloaded videos
            all_videos = searcher.get_downloaded_videos(limit=10000)  # Large limit to get all
            downloaded_count = len([v for v in all_videos if v.get('downloaded')])
            
            # Get unique actresses
            unique_actresses = set()
            for video in all_videos:
                if video.get('actress'):
                    unique_actresses.add(video['actress'])
            
            return jsonify({
                'total_videos': len(all_videos),
                'downloaded_videos': downloaded_count,
                'total_tags': len(all_tags),
                'total_actresses': len(unique_actresses),
                'top_tags': tag_stats[:10],
                'top_actresses': actress_stats[:10]
            })
            
    except Exception as e:
        return jsonify({'error': f'Stats error: {str(e)}'}), 500

@app.route('/api/tags')
def api_tags():
    """Get all available tags."""
    try:
        with VideoSearch() as searcher:
            tags = searcher.get_all_tags()
            return jsonify({'tags': tags, 'total': len(tags)})
    except Exception as e:
        return jsonify({'error': f'Tags error: {str(e)}'}), 500

@app.route('/api/actresses')
def api_actresses():
    """Get all actresses with video counts."""
    try:
        with VideoSearch() as searcher:
            actresses = searcher.get_actress_stats()
            return jsonify({'actresses': actresses, 'total': len(actresses)})
    except Exception as e:
        return jsonify({'error': f'Actresses error: {str(e)}'}), 500

@app.route('/api/videos/recent')
def api_recent_videos():
    """Get recent videos."""
    try:
        days = request.args.get('days', 7, type=int)
        limit = request.args.get('limit', 20, type=int)
        
        with VideoSearch() as searcher:
            videos = searcher.get_recent_videos(days=days, limit=limit)
            return jsonify({
                'videos': videos,
                'total_found': len(videos),
                'days': days
            })
    except Exception as e:
        return jsonify({'error': f'Recent videos error: {str(e)}'}), 500

@app.route('/api/videos/downloaded')
def api_downloaded_videos():
    """Get downloaded videos."""
    try:
        limit = request.args.get('limit', 50, type=int)
        
        with VideoSearch() as searcher:
            videos = searcher.get_downloaded_videos(limit=limit)
            return jsonify({
                'videos': videos,
                'total_found': len(videos)
            })
    except Exception as e:
        return jsonify({'error': f'Downloaded videos error: {str(e)}'}), 500

@app.route('/health')
def health_check():
    """Health check endpoint."""
    return jsonify({'status': 'healthy', 'timestamp': datetime.utcnow().isoformat()})

if __name__ == '__main__':
    # Check if database exists
    if not os.path.exists('scraper.db'):
        print("Warning: scraper.db not found. Please run the scraper first to create the database.")
        print("Starting webapp anyway...")
    
    print("Starting Video Search Engine API...")
    print("API endpoints:")
    print("  - POST /api/search - Search videos")
    print("  - GET  /api/search/<query> - Search videos (GET)")
    print("  - GET  /api/stats - Database statistics")
    print("  - GET  /api/tags - All available tags")
    print("  - GET  /api/actresses - All actresses")
    print("  - GET  /api/videos/recent - Recent videos")
    print("  - GET  /api/videos/downloaded - Downloaded videos")
    print("  - GET  /health - Health check")
    
    app.run(debug=True, host='0.0.0.0', port=5000)