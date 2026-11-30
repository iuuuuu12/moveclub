FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080
WORKDIR /app
COPY server/requirements.txt server/requirements.txt
RUN pip install --no-cache-dir -r server/requirements.txt && useradd --create-home fitness
COPY --chown=fitness:fitness server/ server/
COPY --chown=fitness:fitness web/ web/
USER fitness
EXPOSE 8080
CMD ["sh", "-c", "exec gunicorn --chdir server --bind 0.0.0.0:${PORT} --workers 1 --threads 4 --timeout 60 --access-logfile /dev/null wsgi:application"]
