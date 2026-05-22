from flask import Flask, request, jsonify
from database import init_db, create_event, get_all_events, get_event_by_id, update_event_status
from worker import start_worker_thread
import json

app = Flask(__name__)

# ─────────────────────────────────────────
# POST /events
# Accepts a new event and queues it for delivery
# ─────────────────────────────────────────
@app.route("/events", methods=["POST"])
def ingest_event():
    data = request.get_json()

    # Validate required fields
    if not data:
        return jsonify({"error": "Request body is required"}), 400
    if not data.get("type"):
        return jsonify({"error": "type is required"}), 400
    if not data.get("payload"):
        return jsonify({"error": "payload is required"}), 400
    if not data.get("webhook_url"):
        return jsonify({"error": "webhook_url is required"}), 400

    # Save to DB
    event_id = create_event(
        type=data["type"],
        payload=json.dumps(data["payload"]),  # store as JSON string
        webhook_url=data["webhook_url"]
    )

    # Fetch and return the created event
    event = get_event_by_id(event_id)

    return jsonify(event), 201


# ─────────────────────────────────────────
# GET /events
# Returns all events
# ─────────────────────────────────────────
@app.route("/events", methods=["GET"])
def list_events():
    events = get_all_events()
    return jsonify(events), 200


# ─────────────────────────────────────────
# GET /events/<id>
# Returns one event with full attempt history
# ─────────────────────────────────────────
@app.route("/events/<event_id>", methods=["GET"])
def get_event(event_id):
    event = get_event_by_id(event_id)

    if not event:
        return jsonify({"error": "Event not found"}), 404

    return jsonify(event), 200


# ─────────────────────────────────────────
# POST /events/<id>/retry
# Manually retries a dead event
# ─────────────────────────────────────────
@app.route("/events/<event_id>/retry", methods=["POST"])
def retry_event(event_id):
    event = get_event_by_id(event_id)

    if not event:
        return jsonify({"error": "Event not found"}), 404

    # Only dead events can be manually retried
    if event["status"] != "dead":
        return jsonify({
            "error": "Only dead events can be retried",
            "current_status": event["status"]
        }), 400

    # Reset the event back to pending so worker picks it up
    from datetime import datetime
    now = datetime.utcnow().isoformat()

    update_event_status(
        event_id=event_id,
        status="pending",
        next_retry_at=now,
        attempt_count=0         # reset attempts so full 4 attempts available again
    )

    event = get_event_by_id(event_id)
    return jsonify({
        "message": "Event re-queued for delivery",
        "event": event
    }), 200


# ─────────────────────────────────────────
# Start everything
# ─────────────────────────────────────────
if __name__ == "__main__":
    init_db()               # create tables if not exist
    start_worker_thread()   # start background worker
    app.run(debug=True, port=5000, use_reloader=False)
    # use_reloader=False is important!
    # Flask's reloader starts the app twice which would
    # launch 2 worker threads — we don't want that