# How AIRES works: a simple guide

This guide explains how AIRES is built, one feature at a time, with a diagram for each. Every section starts with the idea in plain words and then shows the flow. Section 10 lists the problems we hit and how we solved them, and section 11 has likely interview questions with answers.

---

## 1. What AIRES is

AIRES is an AI resume coach. You upload your resume as a PDF or Word file, and the app gives you four tools:

1. **Roast:** the AI reads your resume and gives blunt, funny feedback, with a fix for every problem.
2. **Improve:** the AI rewrites your weakest lines and gives your resume a score. Each rewrite you accept raises the score, and you can download the result in your original PDF design.
3. **Mock interview:** you talk out loud with an AI interviewer that asks questions about your resume, follows up on vague answers, and scores you at the end.
4. **Interview prep:** you give it job descriptions, and it works out which skills you're missing, makes a day-by-day study plan, and writes a question bank. You get both as PDFs.

The frontend is built with React, and the backend with Python (FastAPI). The AI model runs on Groq, the voice calls run on LiveKit, and the data lives in Supabase.

---

## 2. The big picture

```mermaid
flowchart LR
    U["👤 You, in the browser"] --> V["Vercel<br/>hosts the website"]
    V -- "every /api request is forwarded" --> R["Render<br/>runs the FastAPI backend"]
    R --> DB[("Supabase Postgres<br/>users, resumes, results")]
    R --> ST[("Supabase Storage<br/>your original files")]
    R --> G["Groq<br/>the AI model"]
    R --> VO["Voyage AI<br/>embeddings for prep"]
    R --> LK["LiveKit Cloud<br/>voice calls"]
    LK <--> A["Interviewer agent<br/>listens, thinks, speaks"]
    A --> G
    U <-. "live audio" .-> LK
```

The website and the backend live on different servers. Even so, your browser only ever talks to the website's address, and Vercel quietly forwards the API calls to Render. We did this because the sign-in cookie then belongs to the same site you're on. Safari blocks cookies from other sites, so without this trick sign-in would break there.

The voice interviewer is a separate program from the backend. It needs heavy speech libraries that the backend doesn't, so keeping them apart keeps the backend small and fast to start on Render's free plan.

### What happens on a normal request

```mermaid
sequenceDiagram
    participant B as Browser
    participant V as Vercel
    participant API as FastAPI on Render
    participant DB as Postgres
    participant AI as Groq
    B->>V: POST /api/resume/123/roast
    V->>API: forwards the request
    API->>DB: Is this resume yours? Is there a saved roast?
    alt a roast is already saved
        DB-->>API: the saved roast
    else no saved roast
        API->>AI: prompt with your resume
        AI-->>API: JSON answer
        API->>DB: save the roast
    end
    API-->>B: the roast
```

---

## 3. How we use the AI model

Every AI feature in the app goes through one shared function called `complete_json`. Having one function means there is one place that talks to the AI provider, reads its answer and handles its errors.

```mermaid
flowchart TD
    A["Build the prompt:<br/>rules + your resume inside resume tags"] --> B["Send it to Groq in JSON mode"]
    B --> C{"Did it answer?"}
    C -- "No: timeout or rate limit" --> E["Raise a clear error.<br/>The page shows Try again"]
    C -- "Yes" --> D{"Does the JSON match<br/>the expected shape?"}
    D -- "No" --> E
    D -- "Yes" --> F["Use the answer"]
```

We ask the model for **JSON**, which is structured data, instead of free text. Then we check the answer against a fixed shape with Pydantic. For example, a roast must have a score from 0 to 10, a headline, and three to five items. If the answer is broken, the user sees a friendly error instead of a crash or a half-empty page.

The prompts also contain safety rules:

- The roast may joke about the page but never about the person, so it never mentions age, gender, school or career gaps.
- Rewrites may only use facts that are already in the resume. When a number is unknown, the model writes a placeholder such as `[X]%` for you to fill in. This stops the AI from inventing achievements.
- Your resume is wrapped in `<resume>` tags, so the model treats it as data to read and not as instructions to follow.

If no AI key is configured, the app uses ready-made sample answers instead. That means anyone can run the project, and the tests run without internet.

---

## 4. Roast

```mermaid
flowchart LR
    A["You pick a heat level:<br/>Mild, Spicy or Scorched"] --> B{"Already roasted<br/>at this level?"}
    B -- "Yes" --> C["Show the saved roast instantly"]
    B -- "No" --> D["Ask the AI"] --> E["Score 0–10, a headline,<br/>and 3–5 burns, each with a fix"] --> F["Save it and show it"]
```

The roast is a single AI call. Each heat level has its own tone instructions. The result is saved, so roasting the same resume at the same level again is instant and costs nothing.

---

## 5. Improve, and how the resume score works

```mermaid
flowchart TD
    A["Your resume text"] --> B["AI call"]
    B --> C["Base score, e.g. 62/100"]
    B --> D["5–8 rewrites, each worth 1–10 points"]
    C --> E["Live score"]
    D --> F{"You accept or skip<br/>each rewrite"}
    F -- "Accept" --> E
    E --> G["Live score = base score<br/>+ points of accepted rewrites"]
```

The AI reads the resume once and returns two things. The first is a **base score** out of 100 for the resume as it is now. The second is a list of rewrites for the weakest lines, and each rewrite says how many points it is worth.

As you accept rewrites, their points are added to the score, which animates upward on screen. The AI is told that the base score plus all the points must stay at or under 97, so no resume reaches a perfect 100.

**A worked example:** the base score is 62. You accept three rewrites worth 8, 5 and 6 points and skip the rest. Your score becomes 62 + 8 + 5 + 6 = **81**.

**To be honest if asked:** the score is the AI's judgement, guided by rules in the prompt. It is not a trained scoring model.

---

## 6. Downloading the edited resume in your own design

This was the hardest part of the project. People don't want a new plain template; they want their own PDF with the better wording. So we edit the original PDF file directly, using a library called PyMuPDF.

```mermaid
flowchart TD
    A["Your original PDF"] --> B["For each accepted rewrite,<br/>find the old line on the page"]
    B --> C["Note its font, size, colour<br/>and position"]
    C --> D["Erase only that line's text.<br/>Lines, icons and shapes stay"]
    D --> E{"Does the new text fit<br/>in the same space?"}
    E -- "Yes" --> F["Write it in the same place,<br/>same font and colour"]
    E -- "No, even at 88% size" --> G["Keep the original line<br/>and tell the user"]
    F --> H["Download the edited PDF"]
    G --> H
```

Finding the old line is fuzzy on purpose. Text pulled out of a PDF is often slightly different from what you see, so we compare words and accept a match when the line is at least 85% similar.

When writing the new text, we reuse the font embedded in your PDF if it contains every letter we need. If it doesn't, we pick the closest standard font. If a rewrite is too long to fit, we keep the original line rather than breaking the layout.

For Word files it's simpler: we replace the paragraph's text and keep its formatting.

There is also a second download, a "Simple PDF". For that one, the AI splits your resume into sections in an editor, and we only trust its split if it kept at least 90% of your words. Otherwise a rule-based splitter does the job.

---

## 7. The voice mock interview

### Getting ready

```mermaid
flowchart LR
    A["You choose the role,<br/>length and difficulty"] --> B["The AI writes questions<br/>based on your resume"]
    B --> C["Questions are saved"]
    C --> D["The backend creates a LiveKit<br/>ticket for a voice room"]
    D --> E["You join the room and<br/>LiveKit sends in the AI interviewer"]
```

The length decides the number of questions: 15 minutes gives 5, 30 minutes gives 8, and 45 minutes gives 12. Each question is tied to something real on your resume. The first is always a warm-up, and the last is always "What questions do you have for me?".

The "ticket" is a signed token. Besides letting you into the room, it tells LiveKit to start our interviewer agent in the same room and tells the agent which interview it is running.

### How the interviewer listens and talks

```mermaid
flowchart LR
    M["🎤 Your voice"] --> VAD["Silero<br/>detects when you stop talking"]
    VAD --> STT["Deepgram<br/>speech → text"]
    STT --> LLM["Groq<br/>decides what to say"]
    LLM --> TTS["Cartesia<br/>text → speech"]
    TTS --> S["🔊 The interviewer's voice"]
```

The agent runs this chain on every turn. The interviewer's prompt makes it behave like a real person:

- It reacts to something specific you said instead of saying "Great answer".
- It asks a follow-up when an answer is vague: one per question, or two on the "tough" setting.
- It speaks in one or two short sentences and never gives feedback during the interview.

### Moving through the questions

The model doesn't decide on its own when to move on. It must call a **tool** (a function we wrote) named `next_question`, and that tool checks whether you've actually answered.

```mermaid
flowchart TD
    A["Interviewer asks a question"] --> B["You answer"]
    B --> C{"Was the answer clear?"}
    C -- "No" --> D["Ask a follow-up"] --> B
    C -- "Yes" --> E["Model calls next_question"]
    E --> F{"Did the candidate<br/>really speak?"}
    F -- "No" --> G["Tool says: wait for an answer"] --> B
    F -- "Yes" --> H{"Any questions left?"}
    H -- "Yes" --> A
    H -- "No" --> I["Thank you, then end_interview"]
```

Without this check, the model sometimes rushed through questions before the candidate had finished.

### Keeping the screen in sync

While you talk, the agent sends small messages to your browser through LiveKit: which question you're on, each new line of the transcript, and "done" at the end. Your browser can send messages back too: pause, resume and repeat the question.

Every line of the transcript is also saved to the database the moment it's spoken, so nothing is lost if the browser closes. If LiveKit isn't available, the interview falls back to the browser's built-in speech features, and you can type your answers instead.

### Scoring

When the interview ends, the transcript goes to the AI with your resume. It returns an overall score out of 100, four sub-scores (Clarity, Specific results, STAR structure and Confidence), plus what you did well and what to improve. Unanswered questions lower the score.

---

## 8. Interview prep with RAG

### What RAG means here

RAG stands for **Retrieval-Augmented Generation**. Instead of asking the AI a question from memory, we first **find the most relevant pieces of text**, then **give those pieces to the AI** along with the question. The AI answers from real evidence, and we can show where each answer came from.

To find relevant text, we turn every passage into an **embedding**: a list of 512 numbers that represents its meaning. Passages about similar things get similar numbers. "Built REST APIs with FastAPI" and "Experience designing web APIs" end up close together, even though they share few words. We measure closeness with **cosine similarity**.

### The whole pipeline

```mermaid
flowchart TD
    A["You give: role, job posts,<br/>days, hours per day"] --> B["1. Read the job posts<br/>(fetch links or use pasted text)"]
    B --> C["2. Split posts and resume<br/>into ~700-character passages"]
    C --> D["3. Turn each passage into<br/>an embedding with Voyage AI"]
    B --> E["4. AI pulls out the skills<br/>each job asks for"]
    E --> F["5. Merge duplicates<br/>(k8s = Kubernetes) and count demand"]
    F --> G["6. For each skill, find the 3 resume<br/>passages that match it best"]
    D --> G
    G --> H["7. AI rates your evidence<br/>from 0 (none) to 3 (strong)"]
    H --> I["8. Priority = demand × gap"]
    I --> J["9. Study plan: hours per skill,<br/>written day by day"]
    I --> K["10. Question bank: questions<br/>with sources quoted"]
    J --> L["📄 Study plan PDF"]
    K --> M["📄 Question bank PDF"]
```

### The retrieval step up close

```mermaid
flowchart LR
    Q["Skill: Docker"] --> QE["Embedding of<br/>'Experience with Docker'"]
    QE --> CMP["Compare with every<br/>resume passage"]
    P1["Passage R1: Skills line"] --> CMP
    P2["Passage R2: Project with Docker"] --> CMP
    P3["Passage R3: Education"] --> CMP
    CMP --> TOP["Chroma returns the top 3<br/>(filtered to resume passages)"]
    TOP --> AI["AI reads them and says:<br/>level 2, used in a project"]
```

### How priority is calculated

A skill matters more when many of the job posts ask for it (**demand**), and when your resume shows little evidence of it (**gap**). We multiply the two, so a skill that every job wants and you don't show comes first. Skills you're already strong in still get a little revision time.

### The study plan and question bank

The total study time (days × hours per day) is shared out between the top skills according to priority, with at least one hour each and a review day at the end. The AI then writes the plan three days at a time, using the relevant job-post passages, so every task links back to what the jobs actually ask for.

For the question bank, we retrieve job-post passages and resume passages for each top skill, label them like `[J1]` and `[R2]`, and ask the AI to write questions that cite those labels. Our code then swaps each label for the exact line it came from, so every question shows its source.

### The vector database: Chroma

The search runs in **Chroma**, a vector database. Each passage is stored with its embedding and a label saying whether it comes from a job post or the resume, and a search can filter on that label ("only resume passages"). Chroma ranks the results by cosine similarity using an **HNSW index**, a graph structure that finds close vectors quickly without comparing against every one.

We keep the vectors in **Postgres as the source of truth** and load them into an in-memory Chroma collection at the start of each run. This way:

- a server restart or a paused prep loses nothing, because Postgres still has every vector;
- there's no separate database server to run or pay for;
- each prep only ever searches its own passages.

**Trade-off to mention:** at our size (a few hundred passages per prep), plain exact search would be just as fast. Chroma earns its place through metadata filters and a clean search API, and it's the piece that would scale. If we ever searched across all users' data, a persistent Chroma server or **pgvector** inside Supabase would be the next step.

### The pipeline as a LangGraph graph

The steps run as a **LangGraph** graph. Each step is a **node**, the arrows are **edges**, and one **conditional edge** decides whether to stop for your review.

```mermaid
flowchart LR
    S([START]) --> RP[read_posts] --> EX[extract] --> IX[index] --> SK[skill_map] --> CV[coverage]
    CV -->|review on| RV["review<br/>interrupt()"]
    CV -->|review off| SP[study_plan]
    RV -->|you submit edits| SP
    SP --> QB[question_bank] --> FN[finish] --> E([END])
```

Three LangGraph features do real work here:

1. **State.** A small shared dictionary that every node reads and updates: the job-post ids, the skill list, the plan and the questions. Large things such as the database session and the Chroma index are passed in as **run context** instead, so they're never saved.
2. **Checkpointer.** After every node, LangGraph saves the state to Postgres (SQLite when running locally). If a step fails, for example because the AI service is rate-limited while writing questions, **Try again resumes at that step** instead of redoing the earlier ones. A prep also survives a server restart.
3. **Human in the loop with `interrupt()`.** If you tick "Let me check the skill map", the `review` node calls `interrupt()`. The graph saves its state and stops, and the page shows the skill map. You can untick skills or correct your level. When you submit, the backend resumes the graph with `Command(resume=your_edits)`, and the plan is written from your edited list.

```mermaid
sequenceDiagram
    participant U as You
    participant API as Backend
    participant G as LangGraph
    participant CP as Checkpointer (Postgres)
    U->>API: Build my prep (review on)
    API->>G: invoke
    G->>CP: save state after each node
    G-->>API: paused at review (interrupt)
    API-->>U: Here's your skill map
    U->>API: Remove Django, Redis = Mentioned
    API->>G: Command(resume=edits)
    CP-->>G: load the saved state
    G->>G: study_plan → question_bank → finish
    API-->>U: Plan and questions ready
```

**Why LangGraph instead of a plain function?** The first version was one long function. It worked, but a failure near the end meant starting again from the beginning, and there was no clean way to pause for a person. LangGraph gives saved state, resuming and pausing without writing that machinery ourselves. The AI calls still go through our own `complete_json` client, because it handles Groq's quirks (malformed JSON, rate limits, request size). So LangGraph does the orchestration and our code does the AI calls.

### Running it in the background

A prep takes a few minutes, which is longer than a web request may last. So the backend starts it as a **background job** and saves its progress in the database, and the page asks for updates every 2.5 seconds.

```mermaid
sequenceDiagram
    participant B as Browser
    participant API as Backend
    participant J as Background job
    participant DB as Database
    B->>API: Create a prep
    API->>DB: Save it as "queued"
    API->>J: Start the job
    API-->>B: Here is the prep id
    loop every 2.5 seconds
        B->>API: How is it going?
        API->>DB: Read step and progress
        API-->>B: "Matching skills to your resume", 48%
    end
    J->>DB: Save the result as "done"
    B->>API: How is it going?
    API-->>B: Done. Here are the results
```

---

## 9. Sign-in and security

We built sign-in ourselves instead of using a service.

```mermaid
sequenceDiagram
    participant B as Browser
    participant API as Backend
    B->>API: Email + password
    API->>API: Check the password with Argon2
    API-->>B: Short access token (15 min, kept in memory)<br/>+ long refresh token (30 days, in a secure cookie)
    Note over B: 15 minutes later
    B->>API: Refresh, sending the cookie
    API->>API: Is this the latest refresh token?
    alt yes
        API-->>B: New access token + new refresh token
    else an old token was reused
        API->>API: Someone may have stolen it.<br/>Sign out that login everywhere
        API-->>B: Please sign in again
    end
```

- **Passwords** are stored as Argon2 hashes, which are designed to be slow to crack.
- **The access token** lives only in the page's memory, so a malicious script can't read it from browser storage.
- **The refresh token** is in a cookie that JavaScript can't read, and the server only stores a hash of it.
- **Every refresh replaces the token.** If an old one is ever used again, we assume it was stolen and end that login.
- **Too many wrong passwords** (5 in 15 minutes) blocks further attempts for a while.
- **Google sign-in** uses the secure OAuth flow with PKCE.
- **Every resume, interview and prep is checked against its owner,** so nobody can open someone else's data by guessing an ID.

**SQL injection:** all database queries are built with SQLAlchemy, which sends user input to the database separately from the SQL command. So input can never change the query itself.

---

## 10. Problems we hit and how we solved them

Each story follows the same shape: what happened, why it happened, and how we fixed it. Tell them in that order in an interview.

**1. The whole browser tab froze when opening the editor.**
After clicking "Edit & download PDF", the page stopped responding completely. The cause was the little mascot animation. It ran in a loop that waited for each animation to finish before starting the next. When the page changed, the animation finished instantly every time, so the loop spun forever and blocked the browser. We let the animation library repeat the animation itself, with no loop. We also learned to reproduce bugs in a real browser: the automated browser didn't show it.

**2. Edited PDFs had invisible broken spaces.**
The edited resume looked fine, but copying its text gave strange symbols instead of spaces. Some PDFs only embed the letters they use, and their font had no space character. That would confuse the applicant-tracking systems that read resumes. Now we only reuse a PDF's font if it contains every character we need, including the space.

**3. The editor sometimes lost whole sections of the resume.**
The AI occasionally returned only part of the resume when splitting it into sections, and that broken copy was saved. Now we count how many of the original words survived, and if it's under 90%, we use a rule-based splitter instead. The lesson: when an AI must not lose anything, check its work and keep a non-AI fallback.

**4. Groq rejected requests with "json_validate_failed".**
Some special characters, such as long dashes and a special non-breaking hyphen, confused the model's JSON output. We now replace those characters with plain ones before sending the text.

**5. The study plan sometimes came back as broken JSON.**
When writing a whole week at once, the model occasionally dropped a bracket, roughly one time in three. We now ask for three days at a time, which gives shorter and more reliable answers, and we retry straight away when the JSON is broken.

**6. "Request too large" from Groq.**
The free plan allows 8,000 tokens per minute and refuses any single request bigger than that. Our resume-matching step repeated the same resume passages for every skill, so the request grew to about 14,000 tokens. Now each passage is sent once, and skills refer to passages by a short label. The largest request dropped to about 1,300 tokens.

**7. Groq has no embedding model.**
RAG needs embeddings, and our Groq account had none available. We kept Groq for writing text and added Voyage AI just for embeddings.

**8. Strong skills were rated "no evidence".**
To save space, the prompt cut each resume passage to 350 characters, which cut off the Skills line. We now send whole passages. The lesson: when RAG gives odd answers, look at exactly what the model was shown.

**9. "Edit & download" sometimes hung and failed.**
Vercel cancels any forwarded request after 120 seconds, and our retries on a slow AI could take longer than that. We gave every request a time budget, stopped retrying after timeouts, and added a "Try again" button.

**10. Pressing Back sometimes showed a blank page.**
The page-transition animation waited for the old page to finish leaving, and sometimes that never happened. We removed the exit animations between pages and added an error boundary, so one broken page can't blank the whole app.

**11. Google sign-in failed in production.**
Google said the return address didn't match. A trailing slash in a setting produced a double slash in the address. Settings now strip trailing slashes automatically.

**12. LinkedIn job links didn't work.**
LinkedIn blocks automated readers and forbids scraping in its terms. We don't try to get around that. The app now spots LinkedIn, Indeed and Naukri links as soon as you add them and tells you to paste the job text instead.

**13. The free servers kept falling asleep.**
Render sleeps after 15 minutes without visitors, and Supabase pauses after 7 days. A scheduled GitHub Action now visits a health check every 10 minutes. The check also runs a small database query, so both stay awake.

---

## 11. Questions an interviewer might ask

**Why did you choose Groq?**
It's very fast, and speed matters most in a voice conversation, where every pause is noticeable. It uses the same API format as OpenAI, so switching providers is easy; Claude is already supported as an option. The downside is the free plan's limits, which we had to design around.

**How do you stop the AI from making things up?**
The prompts allow only facts from the resume and use placeholders for anything unknown. Every answer is checked against a fixed shape. When nothing may be lost, we count the words that survived and fall back to normal code if too many are missing. In prep, every question must cite a passage we retrieved, and we show the exact source line.

**Why Chroma, and why keep the vectors in Postgres too?**
Chroma gives fast similarity search with metadata filters (only job posts, or only the resume). Postgres stays the source of truth, so the Chroma collection can be rebuilt at any time: after a restart, or when a paused prep resumes hours later. At our size exact search would be just as fast, so the honest answer is that Chroma is there for its filters and for scaling, not speed today.

**Why LangGraph?**
It turned a long function into a graph of steps with saved state. That gave three things for free: resuming at the failed step, surviving restarts, and pausing for a person with `interrupt()`. I kept our own LLM client inside the nodes because it already handled Groq's rate limits and malformed JSON.

**What's the difference between state and context in LangGraph?**
State is saved by the checkpointer after every node, so it should be small and serialisable: ids, the skill list, the plan. Context is passed to each run and never saved: the database session and the Chroma index. Putting vectors in the state would have made every checkpoint hundreds of kilobytes.

**How could retrieval get better?**
We could add a reranker, which looks at the top 15 results more carefully and keeps the best 4. We could also combine keyword search with vector search, so exact terms like "gRPC" are never missed.

**How do you know the outputs are good?**
Today we have 61 automated tests for the parts that follow fixed rules, and we review real AI outputs by hand. The next step would be a small test set of resumes and job posts with expected answers, so we can measure quality every time a prompt changes.

**How does the interviewer know you've finished talking?**
A voice-activity model called Silero listens for when you stop speaking. On top of that, the agent can't move to the next question until our code confirms that you actually spoke.

**What if the voice call drops?**
Each transcript line is saved as soon as it's spoken. If LiveKit isn't available at the start, the browser's own speech features take over, and you can also type.

**Can SQL injection break the app?**
No. Every query is built with SQLAlchemy, which keeps user input separate from the SQL command. The bigger AI-specific risk is prompt injection, where a resume contains instructions for the AI. We limit it by marking the resume as data, checking every answer's shape, and not giving the text features any tools.

**How would you scale it?**
We'd move long jobs to a proper job queue, move to a paid AI plan or add a backup provider, add pgvector for large searches, and run more copies of the backend and voice agent.

**What would you do differently?**
We'd build a quality test set from day one, track AI speed and errors in a dashboard, and add end-to-end browser tests, which would have caught the frozen-tab bug earlier.

---

## 12. Numbers worth remembering

| What | Number |
|---|---|
| Interview length → questions | 15, 30, 45 min → 5, 8, 12 questions |
| Follow-ups per question | 1 (2 on "tough") |
| Resume score | base 0–100, rewrites worth 1–10 points, capped at 97 |
| Editor split accepted when | at least 90% of words kept |
| PDF line match | at least 85% similar; text may shrink to 88% |
| Prep passage size | about 700 characters |
| Embedding size | 512 numbers (Voyage `voyage-4-lite`) |
| Resume passages per skill | top 3 |
| Plan days per AI call | 3 |
| Question bank | 10 skills × 6 questions + 10 resume and behavioural questions |
| Groq free plan | 8,000 tokens per minute |
| Sign-in | 15-minute access token, 30-day refresh token, 5 wrong passwords per 15 minutes |
| Tests | 61, all run offline |
| Prep graph | 9 nodes, 1 conditional edge, 1 interrupt |
