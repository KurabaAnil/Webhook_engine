import time
import threading
from datetime import datetime, timedelta
from database import get_pending_events, log_attempt, update_event_status
from delivery import deliver_event
import json

# Retry intervals in seconds
# attempt_count 1 → wait 30 seconds
# attempt_count 2 → wait 5 minutes (300 seconds)
# attempt_count 3 → wait 30 minutes (1800 seconds)
RETRY_INTERVALS = {
    1: 30,       # 30 seconds
    2: 300,      # 5 minutes
    3: 1800,     # 30 minutes
}

MAX_ATTEMPTS = 4  # 1 initial + 3 retries

def process_event(event):
    """
    Tries to deliver one event.
    Updates DB based on success or failure.
    """

    # payload is stored as JSON string in DB, convert it back to dict
    if isinstance(event["payload"], str):
        event["payload"] = json.loads(event["payload"])

    print(f"🚀 Attempting delivery for event {event['id']} (attempt {event['attempt_count'] + 1})")

    # Try to deliver
    success, http_status = deliver_event(event)

    # New attempt count after this try
    new_attempt_count = event["attempt_count"] + 1

    if success:
        # ✅ Delivered successfully
        log_attempt(event["id"], http_status, "success")
        update_event_status(
            event_id=event["id"],
            status="delivered",
            attempt_count=new_attempt_count
        )
        print(f"✅ Event {event['id']} delivered successfully!")

    else:
        # ❌ Failed - decide what to do next
        log_attempt(event["id"], http_status, "failed")

        if new_attempt_count >= MAX_ATTEMPTS:
            # Used all attempts → mark as dead
            update_event_status(
                event_id=event["id"],
                status="dead",
                attempt_count=new_attempt_count
            )
            print(f"💀 Event {event['id']} is dead after {new_attempt_count} attempts")

        else:
            # Still have retries left → schedule next retry
            wait_seconds = RETRY_INTERVALS[new_attempt_count]
            next_retry_at = (datetime.utcnow() + timedelta(seconds=wait_seconds)).isoformat()

            update_event_status(
                event_id=event["id"],
                status="failed",
                next_retry_at=next_retry_at,
                attempt_count=new_attempt_count
            )
            print(f"🔁 Event {event['id']} failed. Retry in {wait_seconds} seconds")

def run_worker():
    """
    Background loop - runs forever
    Every 5 seconds checks DB for events due for delivery
    """
    print("⚙️  Worker started - checking for events every 5 seconds...")

    while True:
        try:
            # Get all events that are due right now
            pending = get_pending_events()

            if pending:
                print(f"📋 Found {len(pending)} event(s) to process")
                for event in pending:
                    process_event(event)
            
        except Exception as e:
            # Worker should never crash - catch all errors
            print(f"❌ Worker error: {e}")

        # Wait 5 seconds before checking again
        time.sleep(5)

def start_worker_thread():
    """
    Starts the worker in a background thread
    so it runs alongside Flask without blocking it
    """
    thread = threading.Thread(target=run_worker, daemon=True)
    # daemon=True means: when Flask stops, worker stops too
    thread.start()
    print("⚙️  Worker thread started in background")