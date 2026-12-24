# An AKP provider in a container. Run it from your provider folder (the one with akp.json and facts/):
#   docker build -t akp https://github.com/SergiuDeveloper/agent-knowledge-protocol.git
#   docker run -d --name akp --restart unless-stopped -p 8400:8400 -v "$PWD:/data" akp
FROM python:3.12-slim
RUN useradd --create-home --uid 10001 akp
WORKDIR /opt/akp
COPY pyproject.toml README.md LICENSE ./
COPY akp ./akp
RUN pip install --no-cache-dir . && rm -rf /opt/akp
USER akp
WORKDIR /data
EXPOSE 8400
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8400/akp/v1/health', timeout=4)"
ENTRYPOINT ["akp"]
CMD ["serve", "--port", "8400"]
