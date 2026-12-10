# The LiveKit interviewer agent, deployed to LiveKit Cloud with `lk agent create` (see README).
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

# Run as a non-root user
RUN useradd --create-home --uid 10001 agent

COPY requirements.txt requirements-agent.txt ./
RUN pip install -r requirements-agent.txt

COPY app ./app
COPY agent.py ./
# Bake the voice-activity model into the image so the agent starts faster
RUN python agent.py download-files && chown -R agent /app
USER agent

CMD ["python", "agent.py", "start"]
