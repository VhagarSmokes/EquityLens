FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements-linux.lock .
RUN python -m pip install --no-cache-dir -r requirements-linux.lock && useradd --create-home equityapp && chown equityapp:equityapp /app
COPY vercel/vendor vendor
COPY setup_assets.py .
RUN python setup_assets.py
COPY . .
USER equityapp
EXPOSE 8002
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s CMD python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:8002/health',timeout=4)"
CMD ["python", "serve.py", "--container"]
