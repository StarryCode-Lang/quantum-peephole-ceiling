# Pinned base image: miniconda3 tag used by the project's environment.yml recipe.
# Note: Docker is not installed on the development host; environment.yml and
# requirements.txt are the authoritative environment specifications.
FROM continuumio/miniconda3:26.5.3-1

WORKDIR /app

# Dependency layer first: environment.yml installs pinned requirements.txt.
COPY environment.yml requirements.txt ./
RUN conda env create -f environment.yml && conda clean -afy

# Application, test, and pinned dataset layer.
COPY pyproject.toml README.md requirements-lock.txt ./
COPY src/ ./src/
COPY experiments/ ./experiments/
COPY analysis/ ./analysis/
COPY scripts/ ./scripts/
COPY tests/ ./tests/
COPY data/ ./data/
COPY release/ ./release/
COPY docs/ ./docs/

# Verify every dataset and pinned file in release/release_manifest.json.
# Run the test suite with:
#   docker run --rm <image> conda run -n q-research python -m pytest tests/ -q -n 2 --dist loadfile
CMD ["conda", "run", "-n", "q-research", "python", "-m", "src.cli", "verify", "--root", "/app"]
