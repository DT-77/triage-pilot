# The sandbox: Python and pytest, nothing else.
FROM python:3.14.11-slim@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0
COPY requirements.txt /requirements.txt
RUN pip install --no-cache-dir --no-compile --require-hashes -r /requirements.txt
USER 65534:65534
