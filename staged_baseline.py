import json

from tests.support import GuideFixture, sample


def run(guide):
    draft = sample()["draft"]
    draft["menus"]["root"].append({
        "key": "123", "revision_id": "m-steps", "next_menu": "root",
    })
    edition = guide.install(draft)
    opened = guide.checked("POST", "/calls", {
        "call_id": "regular", "edition_id": edition["edition_id"], "tick": 10,
    }, status=201)
    guide.checked("POST", "/calls/regular/keys", {
        "request_id": "one", "tick": 11, "digits": "1",
    })
    pending = guide.checked("POST", "/calls/regular/keys", {
        "request_id": "two", "tick": 12, "digits": "2",
    })
    root_prompt = opened["airings"][0]["prompt"]
    expected_prompt = "按 1 听渡口往事，按 12 听渡船录音，按 123 听石阶录音"
    if root_prompt != expected_prompt:
        raise AssertionError(root_prompt)
    if pending["airings"] or pending["window"]["prefix"] != "12":
        raise AssertionError(pending)
    selected = guide.checked("POST", "/calls/regular/keys", {
        "request_id": "three", "tick": 13, "digits": "3",
    })["airings"]
    actual = [(item["key"], item["revision_id"]) for item in selected]
    if actual != [("123", "m-steps")]:
        raise AssertionError(selected)
    closed = guide.checked("POST", "/calls/regular/close", {"request_id": "end"})
    recap_id = closed["recap_id"]
    recap = guide.checked("GET", f"/calls/regular/history?recap_id={recap_id}")["airings"]
    expected_ids = [opened["airings"][0]["receipt_id"], selected[0]["receipt_id"]]
    if [item["receipt_id"] for item in recap] != expected_ids:
        raise AssertionError(recap)
    return {"root_prompt": root_prompt, "after_12": pending["window"],
            "after_123": actual, "recap": recap}


def main():
    with GuideFixture() as guide:
        result = run(guide)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
