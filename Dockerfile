# Backend image: the Python pipeline (corpus, indexing, retrieval, eval), and later
# the FastAPI app. Linux, like CI, so the same dependency versions run everywhere.
FROM python:3.11-slim AS backend

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    POETRY_VIRTUALENVS_CREATE=false \
    POETRY_NO_INTERACTION=1 \
    HF_HOME=/cache/huggingface

RUN pip install "poetry==2.0.1"

WORKDIR /app

# Dependencies first, in their own layer: editing code doesn't reinstall them.
COPY pyproject.toml poetry.lock README.md ./
RUN poetry install --no-root --no-cache

# Then the project itself (in compose, the source folder is also mounted over /app,
# so code edits apply without rebuilding).
COPY src ./src
RUN poetry install --only-root --no-cache

CMD ["pytest"]

# Notebook image: the backend plus Jupyter, for the walkthrough notebooks in notebooks/.
# Installed with pip on top of the backend, outside the Poetry lock, on purpose: the
# backend image and CI stay free of Jupyter, and adding it doesn't rebuild the ~2 GB
# dependency layer above.
FROM backend AS notebook
RUN pip install "jupyterlab>=4.4,<5" "pandas>=2.2,<3"
CMD ["jupyter", "lab", "--ip=0.0.0.0", "--port=8888", "--no-browser", "--allow-root", \
     "--IdentityProvider.token=", "--ServerApp.root_dir=/app"]
