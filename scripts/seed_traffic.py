"""Replay a realistic mix of visitor questions through the live API (for the admin screenshots and demos).

    uv run python scripts/seed_traffic.py [--base http://127.0.0.1:8000]
Names and emails below are invented (example.com is reserved for documentation).
"""
import argparse, time
import httpx

CONVERSATIONS = [
    ["How much is a routine cleaning?", "Do you take Delta Dental?"],
    ["Are you open on Saturdays?", "What time do you close on Friday?"],
    ["Do you offer dental implants?"],
    ["Do you offer dental implants?"],
    ["What is your cancellation policy?"],
    ["Do you provide sedation or laughing gas?"],
    ["How much does whitening cost?", "Is it going to make my teeth sensitive?"],
    ["Do you offer dental implants?"],
    ["Is there parking?"],
    ["Do you treat toddlers?"],
    ["Do you provide sedation or laughing gas?"],
    ["How much does a dental bridge cost?"],
    ["What is the weather like in Marlow Bay today?"],
    ["Who is the dentist?"],
    ["Do you have a TMJ specialist?"],
    ["Can I pay with Bitcoin?"],
]
LEADS = [
    (2, "Dana Whitfield", "dana.whitfield@example.com"),
    (5, "Priyanka Das", "priyanka.das@example.com"),
    (11, "Jonas Berg", "jonas.berg@example.com"),
]

ap = argparse.ArgumentParser(); ap.add_argument("--base", default="http://127.0.0.1:8000"); a = ap.parse_args()
c = httpx.Client(base_url=a.base, timeout=30)
for i, qs in enumerate(CONVERSATIONS):
    cid = None
    for q in qs:
        r = c.post("/api/chat", json={"site": "demo", "message": q, "conversation_id": cid}).json()
        cid = r["conversation_id"]
        last = (q, r)
    for idx, name, email in LEADS:
        if idx == i and last[1]["offer_lead"]:
            c.post("/api/lead", json={"site": "demo", "name": name, "email": email, "question": last[0], "conversation_id": cid})
    time.sleep(0.3)
print("seeded", len(CONVERSATIONS), "conversations")
