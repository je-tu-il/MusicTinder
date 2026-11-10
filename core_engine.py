# -*- coding: utf-8 -*-
"""MusicTinder - Audio Swiper & Curation Engine"""
def categorize_track_swipe(track_meta, swipe_direction):
    # swipe_direction: 'right' (keep), 'left' (delete), 'up' (favorite)
    action = "FAVORITE" if swipe_direction == "up" else "KEEP" if swipe_direction == "right" else "TRASH"
    return {
        "title": track_meta.get("title", "Unknown"),
        "artist": track_meta.get("artist", "Unknown"),
        "decision": action,
        "target_playlist": "BestOf" if action == "FAVORITE" else "Library" if action == "KEEP" else "RecycleBin"
    }
