import json

from app import app


AI_LIKE_TEXT = (
    "It is important to understand that technology plays a vital role in today's "
    "world. It is important to understand that technology plays a vital role in "
    "today's world. It is important to understand that education plays a vital "
    "role in today's world. It is important to understand that communication "
    "plays a vital role in today's world. It is important to understand that "
    "innovation plays a vital role in today's world. In conclusion, many "
    "different factors are essential for society overall, and these various "
    "aspects are significant for people today."
)

UNCERTAIN_TEXT = (
    "The sun dipped below the horizon, painting the sky in hues of amber and "
    "rose. I sat on the porch, coffee in hand, watching the neighborhood slowly "
    "go quiet."
)

HUMAN_LIKE_TEXT = (
    "Marta found the bus receipt under a cracked blue mug. Rain tapped the shop "
    "window while Luis argued with the repair clerk about a missing brass screw. "
    "By dusk, their map had three new circles, two crossed-out roads, and one "
    "stubborn coffee stain. The ferry horn sounded twice from the harbor. "
    "Someone laughed near the bakery, then the lights flickered above the "
    "counter. Marta folded the receipt into her coat pocket and decided to walk "
    "home through Maple Lane instead of calling a cab."
)


def print_json(title, data):
    print(f"\n=== {title} ===")
    print(json.dumps(data, indent=2))


def main():
    client = app.test_client()

    submissions = {}
    for name, text in {
        "high-confidence human": HUMAN_LIKE_TEXT,
        "uncertain": UNCERTAIN_TEXT,
        "high-confidence AI": AI_LIKE_TEXT,
    }.items():
        response = client.post(
            "/submit",
            json={"text": text, "creator_id": "demo-user"},
            environ_base={"REMOTE_ADDR": f"127.0.0.{len(submissions) + 2}"},
        )
        data = response.get_json()
        submissions[name] = data
        print_json(
            f"Submit: {name}",
            {
                "status_code": response.status_code,
                "content_id": data["content_id"],
                "confidence": data["confidence"],
                "label": data["label"],
                "signal_scores": {
                    key: value["score"] for key, value in data["signals"].items()
                },
            },
        )

    appealed_content_id = submissions["high-confidence AI"]["content_id"]
    appeal_response = client.post(
        "/appeal",
        json={
            "content_id": appealed_content_id,
            "creator_id": "demo-user",
            "reason": "I wrote this myself and want a human review.",
        },
    )
    print_json("Appeal", appeal_response.get_json())

    audit_response = client.get(f"/audit/{appealed_content_id}")
    print_json("Audit for Appealed Content", audit_response.get_json())

    log_response = client.get("/log")
    log_entries = log_response.get_json()["entries"]
    print_json("Most Recent Log Entries", {"entries": log_entries[-5:]})

    rate_statuses = []
    for _ in range(11):
        response = client.post(
            "/submit",
            json={"text": UNCERTAIN_TEXT, "creator_id": "rate-demo-user"},
            environ_base={"REMOTE_ADDR": "10.0.0.99"},
        )
        rate_statuses.append(response.status_code)
    print_json("Rate Limit Check", {"status_codes": rate_statuses})

    analytics_response = client.get("/analytics")
    analytics_html = analytics_response.get_data(as_text=True)
    print_json(
        "Analytics Dashboard Check",
        {
            "status_code": analytics_response.status_code,
            "contains_detection_patterns": "Detection Patterns" in analytics_html,
            "contains_appeal_rate": "Appeal rate" in analytics_html,
            "contains_average_confidence": "Average confidence" in analytics_html,
        },
    )


if __name__ == "__main__":
    main()
