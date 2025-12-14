"""
Background Sync Service
Periodically syncs new emails for all users.
"""

import asyncio
from datetime import datetime, timedelta
from typing import Optional
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from backend.services.ingestion import IngestionPipeline
from backend.services.google_auth import TOKEN_STORAGE_PATH


# Track last sync times per user
_last_sync: dict[str, datetime] = {}

# Scheduler instance
_scheduler: Optional[AsyncIOScheduler] = None


def get_all_user_ids() -> list[str]:
    """Get all user IDs with stored tokens."""
    users = []
    if TOKEN_STORAGE_PATH.exists():
        for token_file in TOKEN_STORAGE_PATH.glob("*.json"):
            user_id = token_file.stem
            users.append(user_id)
    return users


async def sync_user_emails(user_id: str) -> dict:
    """Sync emails for a single user."""
    global _last_sync
    
    # Get last sync time
    last_sync = _last_sync.get(user_id)
    if last_sync is None:
        # First sync - use 1 hour ago
        last_sync = datetime.now() - timedelta(hours=1)
    
    # Format for Gmail API
    since_timestamp = last_sync.strftime("%Y/%m/%d")
    
    # Run sync
    pipeline = IngestionPipeline(user_id)
    result = pipeline.run_incremental_sync(since_timestamp)
    
    # Update last sync time
    _last_sync[user_id] = datetime.now()
    
    return {
        "user_id": user_id,
        "synced_at": datetime.now().isoformat(),
        **result
    }


async def sync_all_users() -> list[dict]:
    """Sync emails for all users."""
    results = []
    user_ids = get_all_user_ids()
    
    for user_id in user_ids:
        try:
            result = await sync_user_emails(user_id)
            results.append(result)
        except Exception as e:
            results.append({
                "user_id": user_id,
                "error": str(e)
            })
    
    return results


def start_scheduler(interval_minutes: int = 5) -> AsyncIOScheduler:
    """Start the background scheduler."""
    global _scheduler
    
    if _scheduler is not None:
        return _scheduler
    
    _scheduler = AsyncIOScheduler()
    
    # Add job to sync all users
    _scheduler.add_job(
        sync_all_users,
        trigger=IntervalTrigger(minutes=interval_minutes),
        id="sync_all_users",
        name="Sync all user emails",
        replace_existing=True,
    )
    
    _scheduler.start()
    print(f"Background scheduler started (syncing every {interval_minutes} minutes)")
    
    return _scheduler


def stop_scheduler():
    """Stop the background scheduler."""
    global _scheduler
    
    if _scheduler:
        _scheduler.shutdown()
        _scheduler = None
        print("Background scheduler stopped")


def get_scheduler() -> Optional[AsyncIOScheduler]:
    """Get the current scheduler instance."""
    return _scheduler


async def trigger_manual_sync(user_id: str) -> dict:
    """Trigger a manual sync for a specific user."""
    return await sync_user_emails(user_id)

