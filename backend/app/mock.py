"""Canned responses so the app runs end to end before an LLM key is configured."""

roasts = {
    "mild": {
        "meter": 3,
        "headline": "Solid bones. It just needs a little more you in it.",
        "items": [
            {"section": "Summary", "quote": "Results-driven team player.", "burn": "A safe opener. Safe is forgettable.", "fix": "Name your role, years and one result."},
            {"section": "Experience", "quote": "Responsible for social media.", "burn": "We believe you. Now show us.", "fix": "Say what you grew, and by how much."},
            {"section": "Skills", "quote": "Word, Email, Internet", "burn": "These are a given in 2026.", "fix": "List the tools you actually use for marketing."},
        ],
    },
    "spicy": {
        "meter": 7,
        "headline": "This reads like a terms-of-service page. It's all there, and nobody's finishing it.",
        "items": [
            {"section": "Summary", "quote": "Results-driven team player.", "burn": "Buzzword bingo, and you won on line one.", "fix": "Name your role, years and one result."},
            {"section": "Experience", "quote": "Responsible for social media.", "burn": "So was the scheduling tool.", "fix": "Say what you grew, and by how much."},
            {"section": "Skills", "quote": "Word, Email, Internet", "burn": "“Internet” is a bold thing to claim.", "fix": "List the tools you actually use for marketing."},
        ],
    },
    "scorched": {
        "meter": 10,
        "headline": "A recruiter skimmed this for six seconds and remembered the font.",
        "items": [
            {"section": "Summary", "quote": "Results-driven team player.", "burn": "Which results? Which team? Which planet?", "fix": "Name your role, years and one result."},
            {"section": "Experience", "quote": "Responsible for social media.", "burn": "Responsible like a houseplant is responsible for oxygen.", "fix": "Say what you grew, and by how much."},
            {"section": "Skills", "quote": "Word, Email, Internet", "burn": "Next up: “Proficient in chairs.”", "fix": "List the tools you actually use for marketing."},
        ],
    },
}

rewrites = {
    "baseScore": 58,
    "items": [
        {"id": "r1", "section": "Summary", "before": "Results-driven team player passionate about synergy.", "after": "Marketing associate running social and email for consumer brands.", "points": 5},
        {"id": "r2", "section": "Experience", "before": "Responsible for managing social accounts.", "after": "Ran 4 brand accounts, growing followers [X]% in [N] months.", "points": 6},
        {"id": "r3", "section": "Experience", "before": "Helped with email campaigns.", "after": "Wrote and A/B tested weekly newsletters for [SIZE] readers.", "points": 6},
        {"id": "r4", "section": "Experience", "before": "Worked on various projects with the team.", "after": "Planned and shipped [N] product launch campaigns with design and sales.", "points": 4},
        {"id": "r5", "section": "Skills", "before": "Word, Email, Internet", "after": "Meta Ads, Mailchimp, Canva, Google Analytics, Notion", "points": 7},
        {"id": "r6", "section": "Education", "before": "Graduated from college.", "after": "B.A. Communications, [UNIVERSITY], [YEAR]", "points": 3},
    ],
}

question_bank = [
    {"q": "Walk me through your current role.", "from": "Marketing associate running social and email for consumer brands."},
    {"q": "Which channel do you own end to end, and how do you measure it?", "from": "Ran 4 brand accounts, growing followers."},
    {"q": "Tell me about a test result that surprised you.", "from": "Wrote and A/B tested weekly newsletters."},
    {"q": "How do you decide what to post when five brands compete for your time?", "from": "Ran 4 brand accounts."},
    {"q": "Describe a campaign that underperformed. What did you change?", "from": "Planned and shipped product launch campaigns."},
    {"q": "How do you work with design when the deadline is tomorrow?", "from": "Planned campaigns with design and sales."},
    {"q": "Which metric would you report to a CEO, and why that one?", "from": "Google Analytics"},
    {"q": "Why this role, and why now?", "from": "Marketing associate"},
    {"q": "Tell me about a time you disagreed with a manager.", "from": "Worked with design and sales."},
    {"q": "How do you keep a brand voice consistent across channels?", "from": "Ran 4 brand accounts."},
    {"q": "What would your first 30 days here look like?", "from": "Marketing associate"},
    {"q": "What questions do you have for me?", "from": "Your resume, overall"},
]


def score(transcript: list[dict]) -> dict:
    answers = [line["text"] for line in transcript if line.get("who") == "You"]
    avg_words = sum(len(a.split()) for a in answers) / len(answers) if answers else 0
    with_numbers = sum(any(c.isdigit() for c in a) for a in answers)
    base = min(90, 40 + avg_words * 1.5)
    names = ["Clarity", "Specific results", "Structure (STAR)", "Confidence"]
    metrics = []
    for i, name in enumerate(names):
        bump = with_numbers * 8 - 10 if i == 1 else (i - 1.5) * 4
        metrics.append({"name": name, "score": round(max(20, min(98, base + bump)))})
    return {
        "overall": round(sum(m["score"] for m in metrics) / len(metrics)),
        "metrics": metrics,
        "strengths": ["Answers stayed on topic.", "You tied answers back to real work on your resume."],
        "improvements": ["Lead with a number: “grew 32%” beats “grew a lot”.", "Close each story with what you learned or would repeat."],
    }
