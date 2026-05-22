import hmac
import hashlib
import json
import requests

# This is your secret signing key
# In a real app this would be in an environment variable
# For this assessment, hardcoded is fine - just document it in README
SIGNING_KEY = "webhook_secret_key_nestack"

def generate_signature(payload_str):
    """
    Creates HMAC-SHA256 signature from the payload string
    Customer uses this same method to verify the request came from you
    """
    signature = hmac.new(
        key=SIGNING_KEY.encode("utf-8"),
        msg=payload_str.encode("utf-8"),
        digestmod=hashlib.sha256
    ).hexdigest()
    return f"sha256={signature}"

def deliver_event(event):
    """
    Attempts to POST the event to the customer's webhook URL
    Returns (success: bool, http_status: int or None)
    
    success = True  → delivery worked (2xx response)
    success = False → failed (non-2xx, timeout, or network error)
    http_status = None means timeout or connection error
    """

    # Convert payload to JSON string for sending
    payload_str = json.dumps(event["payload"])

    # Generate signature
    signature = generate_signature(payload_str)

    # Headers to send with the request
    headers = {
        "Content-Type": "application/json",
        "X-Webhook-Signature": signature,   # customer uses this to verify
        "X-Event-Type": event["type"],
        "X-Event-ID": event["id"],
    }

    try:
        response = requests.post(
            url=event["webhook_url"],
            data=payload_str,
            headers=headers,
            timeout=10      # wait max 10 seconds, then treat as failure
        )

        # Any 2xx status code = success
        if 200 <= response.status_code < 300:
            return True, response.status_code   # success ✅
        else:
            return False, response.status_code  # non-2xx = failure ❌

    except requests.exceptions.Timeout:
        # Request took more than 10 seconds
        print(f"⏱️ Timeout delivering event {event['id']}")
        return False, None

    except requests.exceptions.ConnectionError:
        # Could not reach the URL at all
        print(f"🔌 Connection error delivering event {event['id']}")
        return False, None

    except Exception as e:
        # Any other unexpected error
        print(f"❌ Unexpected error delivering event {event['id']}: {e}")
        return False, None