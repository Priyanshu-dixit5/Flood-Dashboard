from datetime import date, timedelta
from apscheduler.schedulers.background import BackgroundScheduler
from flood_dashboard.sentinel_downloader import fetch_and_extract

_scheduler = None


def scheduled_job():
    print("🔁 [Scheduler] Running auto download...")
    footprint = "POLYGON((77.0 30.5, 77.0 23.8, 84.5 23.8, 84.5 30.5, 77.0 30.5))"
    today = date.today()
    week_ago = today - timedelta(days=7)

    try:
        result = fetch_and_extract(
            footprint=footprint,
            start_date=week_ago.strftime("%Y-%m-%d"),
            end_date=today.strftime("%Y-%m-%d"),
        )
        print(f"✅ [Scheduler] {result.get('message', 'Data downloaded successfully.')}")
    except Exception as e:
        print(f"❌ [Scheduler] Download failed: {str(e)}")


def start():
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        return _scheduler

    _scheduler = BackgroundScheduler(daemon=True)
    _scheduler.add_job(scheduled_job, 'cron', hour=10, minute=0, id='daily_sentinel_download', replace_existing=True)
    _scheduler.start()
    print("✅ APScheduler started to run at 10 AM daily")
    return _scheduler
