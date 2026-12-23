# syntax=docker/dockerfile:1
FROM node:26-alpine@sha256:5f34ae846dc28d3666d2929d94301a3cf79ca946c36f467525ee869dfb171e33 AS frontend-builder

WORKDIR /app
COPY explorer/package*.json ./explorer/
WORKDIR /app/explorer
RUN npm ci

COPY explorer/ ./
RUN mkdir -p /app/semantica && npm run build

# OpenSSL (openssl, libssl3t64, openssl-provider-legacy) is patched in the
# runtime stage's --only-upgrade layer below, not by bumping this digest:
# Debian ships fixes to trixie-security well before the python:3.13-slim tag
# is rebuilt on top of them.
#
# Pinned to 3.13, NOT 3.14. The image must stay inside the supported range in
# pyproject.toml (`requires-python = ">=3.11.5,<3.14"`, Install Matrix 3.11, 3.11.5-3.13)
# and on the interpreter explorer-extra-py313.txt below was resolved for.
# Dependabot bumped this to python:3.14-slim in #1290 (which broke the build:
# no cp314 wheel for gensim, so pip compiled it and the slim image has no gcc)
# and again in #1547; .github/dependabot.yml now ignores python minor/major
# bumps for this image. gensim (extras graph-embeddings / split-topic) still
# ships no cp314 wheel. Raise the ceiling in pyproject.toml, the Install Matrix
# and this image together once 3.14 is verified, not with a lone image bump.
FROM python:3.13-slim@sha256:8d9d0b8bcf6506481eae4907c18f5e3e7902e629f5f6d684f9e7c32e85e3ddf0 AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FALKORDB_HOST=falkordb \
    FALKORDB_PORT=6379 \
    ALLOWED_ORIGINS=http://localhost:8000,http://127.0.0.1:8000

WORKDIR /app

# Debian trixie-security already ships fixed builds for these base-image OS
# packages (Trivy library/semantica alerts, all CVE-2026-*):
# - #6151-#6162: perl-base (7 CVEs across perl core, Storable, Archive::Tar
#   and IO::Compress - all fixed by the same upstream perl source upload),
#   libpcre2-8-0 (2 CVEs), libsqlite3-0 (2 CVEs, FTS5), and gzip (1 CVE, LZH
#   decompression).
# - #6167-#6172: openssl, libssl3t64 and openssl-provider-legacy (one source
#   package, fixed in 3.5.7-1~deb13u3) for CVE-2026-84782 (DTLS handshake
#   retransmission out-of-bounds read) and CVE-2026-75804 (QUIC connection
#   flow control not enforced). Neither is reachable here - uvicorn serves
#   plain HTTP/TCP, no DTLS or QUIC - but patching clears the alerts.
# - #6195-#6196: apt and libapt-pkg7.0 (one source package, fixed in 3.0.4,
#   DSA-6607-1) for CVE-2026-109518 (an on-path attacker can get an
#   unverified package installed by abusing hard-link reuse on download
#   retries). Only reachable while apt runs, i.e. during this build, but
#   patching clears the alerts.
# - #6199-#6200: zlib1g (fixed in 1:1.3.dfsg+really1.3.1-1+deb13u1) for
#   CVE-2026-76844 and CVE-2026-85091 (heap buffer overflow in gz_vacate()).
# - #6201: libzstd1 (fixed in 1.5.7+dfsg-1+deb13u1) for CVE-2026-124851
#   (decompressed output can leak up to 64 KiB of an internal buffer left
#   over from earlier decompressions on the same context).
# - #6202-#6203: libc6 and libc-bin (one source package, fixed in
#   2.41-12+deb13u6) for CVE-2026-136270 (privilege escalation in AT_SECURE
#   programs via the OUTPUT_CHARSET environment variable).
# - #6204-#6205: passwd and login.defs (shadow source package, fixed in
#   1:4.17.5-0+deb13u1) for CVE-2026-150246 (local privilege escalation via a
#   --prefix symlink race). The app runs as the unprivileged `semantica` user
#   with a nologin shell, but patching clears the alerts.
#
# --only-upgrade scopes this to just the named packages instead of a
# blanket `apt-get upgrade` (terrascan AC_DOCKER_0052 - that breaks build
# reproducibility), but deliberately WITHOUT a `pkg=version` pin like the
# setuptools pin below: unlike PyPI, Debian's live mirrors only ever serve the current
# point release of a package, not every historical one. A pin to today's
# fixed version (e.g. perl-base=5.40.1-6+deb13u1) would 404 the day Debian
# ships deb13u2 and break every build that hits this layer - CI, Cloud
# Build, and local Compose alike. Leaving the version unpinned means apt
# always resolves to whatever trixie-security currently has, which is
# guaranteed >= today's fixed version since security repos never regress.
#
# The two skips below are for alerts #6197/#6198. Both rules mean "don't drive
# the interactive `apt` CLI from a RUN, use apt-get" - which this layer does.
# They fire on the bare word `apt` in the package list, i.e. the Debian
# *package* named apt being upgraded for CVE-2026-109518 above, not on a
# command. Dropping it from the list would reopen #6195.
# checkov:skip=CKV_DOCKER_9:apt-get is the command; `apt` here is the name of the package being upgraded
# ts:skip=AC_DOCKER_0002 apt-get is the command; `apt` here is the name of the package being upgraded
RUN apt-get update \
    && apt-get install -y --no-install-recommends --only-upgrade \
        perl-base \
        libpcre2-8-0 \
        libsqlite3-0 \
        gzip \
        openssl \
        libssl3t64 \
        openssl-provider-legacy \
        apt \
        libapt-pkg7.0 \
        zlib1g \
        libzstd1 \
        libc6 \
        libc-bin \
        passwd \
        login.defs \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --system semantica \
    && useradd --system --gid semantica --home-dir /app --shell /usr/sbin/nologin semantica

COPY pyproject.toml README.md LICENSE MANIFEST.in \
     .github/requirements/explorer-extra-py313.txt .github/requirements/pep517-build.txt ./
COPY semantica/ ./semantica/
COPY integrations/ ./integrations/
COPY --from=frontend-builder /app/semantica/static ./semantica/static

# explorer-extra-py313.txt is `uv pip compile pyproject.toml --extra explorer
# --python-version 3.13 --constraint requirements-ci.txt --generate-hashes`
# (see ci.yml's explorer-extra-py311.txt for the CI counterpart, resolved
# for CI's python 3.11 instead - the two aren't interchangeable: audioread
# (via librosa) needs standard-aifc/standard-sunau only on python>=3.13,
# since aifc/sunau left stdlib there, so a 3.11-resolved lockfile is
# missing hashes pip needs on this image's actual 3.13 interpreter and
# --require-hashes fails outright rather than silently under-pinning).
# Every fetched package is hash-verified (Scorecard Pinned-Dependencies)
# and pinned to the same versions CI audited, e.g.
# setuptools==84.2.1 (which also replaces the base image's vulnerable
# 70.3.0, CVE-2025-47273 - nothing else in the tree pulls a newer copy).
# --no-deps on the local package itself: it's our own source tree, not a
# fetch, so there's nothing to hash-pin there - but `pip install .` still
# does a PEP 517 build, which by default creates an *isolated* build env
# and fetches [build-system] requires (setuptools, wheel) completely
# outside any hash checking. pep517-build.txt pins that exact
# build-system.requires; installing it first and passing
# --no-build-isolation makes pip reuse those hash-verified copies instead
# of fetching its own.
#
# pip itself is uninstalled once it's done: nothing in the running app
# shells out to it, and it carries its own vendored urllib3 in
# pip/_vendor that the hash-pinned urllib3==2.8.0 above can't replace.
# pip 26.2.1 (the latest release, and what the base image ships) vendors
# urllib3 2.7.0, which Trivy flags for CVE-2026-97689 (unbounded chunk-size
# buffering) and CVE-2026-97687 (HTTPS proxy TLS settings override) -
# alerts #6173/#6174. Removing pip clears both, and keeps the next vendored
# CVE out of the image too, rather than waiting on a pip release.
RUN pip install --no-cache-dir -r explorer-extra-py313.txt -r pep517-build.txt --require-hashes \
    && pip install --no-cache-dir --no-deps --no-build-isolation . \
    && rm -f explorer-extra-py313.txt pep517-build.txt \
    && python -m pip uninstall --yes pip \
    && chown -R semantica:semantica /app

USER semantica

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import json, urllib.request; data=json.load(urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)); raise SystemExit(0 if data.get('status') == 'ok' else 1)"

CMD ["python", "-m", "uvicorn", "semantica.explorer.app:app", "--host", "0.0.0.0", "--port", "8000"]
