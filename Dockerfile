FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DB=/data/twiggy.db
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --system --uid 10001 genie && mkdir /data && chown genie /data
COPY commerce.py app.py agent.py planner.py index.html ./
COPY twiggy_genie_v1/*.json ./twiggy_genie_v1/
USER genie
EXPOSE 8000
CMD ["sh","-c","exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}"]
