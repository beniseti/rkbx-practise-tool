# Se construye desde la raíz del repositorio (necesita la página de revisión de la app):
#   docker build -f cloud/Dockerfile -t rkbx-cloud .
FROM python:3.12-slim
WORKDIR /srv
COPY cloud/pyproject.toml cloud/pyproject.toml
COPY cloud/rkbx_cloud cloud/rkbx_cloud
RUN pip install --no-cache-dir ./cloud
COPY src/rkbx_practice/review/review.html src/rkbx_practice/review/review.en.json /srv/
ENV REVIEW_HTML=/srv/review.html OFFSETS_DIR=/srv/offsets PYTHONUNBUFFERED=1
RUN useradd --create-home app
# Punto de partida; luego el servidor los baja solo de GitHub (OFFSETS_SYNC_MINUTES), por eso es del usuario app
COPY --chown=app:app data/offsets /srv/offsets
RUN mkdir -p /srv/offset_submissions && chown app:app /srv/offset_submissions
ENV OFFSET_SUBMISSIONS_DIR=/srv/offset_submissions
USER app
EXPOSE 8000
CMD ["python", "-m", "rkbx_cloud", "serve", "--host", "0.0.0.0", "--port", "8000"]
