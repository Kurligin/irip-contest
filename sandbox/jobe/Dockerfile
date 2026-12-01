# Jobe (github.com/trampgeek/jobe, the sandbox of Moodle CodeRunner) with fixed language
# versions: C/C++ GCC 14 (-std=gnu++17/20/23 by the variant), Python 3.12 and 3.13,
# OpenJDK 21, Go 1.27. Follows trampgeek/jobeinabox, on Ubuntu 24.04 LTS instead of 26.04
# (its Python 3.12 is the one teachers asked for) and without Octave, Node.js and Pascal.
# Build: docker compose build jobe. No Rust: rustup's minimal toolchain alone is 525 MB
# (rustc 1.100.1, measured on 2026-12-01).

FROM ubuntu:24.04 AS fetch
ARG TARGETARCH
ARG JOBE_COMMIT=2b6dc76b354015474a4ca128256ab9c853c3385a
ARG GO_VERSION=1.27.4
ARG GO_SHA256_amd64=7226736c2339719cda28fbf3a54d71aa63bcefe376e98cef00034268dab24840
ARG GO_SHA256_arm64=3392582988a273a87ab5043ee1b2c9c17a2c3c00580bf9326c47a2e0aaaeac92
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
# the commit of tag v2.2.2; a pinned commit, not the tag, which can move
RUN curl -fsSL -o /jobe.tgz \
        "https://github.com/trampgeek/jobe/archive/${JOBE_COMMIT}.tar.gz" \
    && mkdir /jobe && tar -C /jobe --strip-components=1 -xzf /jobe.tgz
# The standard library compiled once, pure Go; GoTask compiles and links against it with
# the bare compiler and linker. Only those two tools and the archives go to the image;
# no debug info (-dwarf=false, link -s -w): 40 MB less, a student needs no debugger.
# One step that removes the toolchain: the build cache keeps 160 MB, not 700.
RUN set -e; \
    curl -fsSL -o /go.tgz "https://go.dev/dl/go${GO_VERSION}.linux-${TARGETARCH}.tar.gz"; \
    eval "sum=\$GO_SHA256_${TARGETARCH}"; \
    echo "$sum  /go.tgz" | sha256sum -c -; \
    tar -C /usr/local -xzf /go.tgz; \
    export PATH=/usr/local/go/bin:$PATH CGO_ENABLED=0 GOCACHE=/tmp/gocache; \
    mkdir -p /opt/go/bin /opt/go/pkg; \
    cp "$(go env GOTOOLDIR)/compile" "$(go env GOTOOLDIR)/link" /opt/go/bin/; \
    go list -e -p 2 -export -deps -gcflags=all=-dwarf=false \
        -f '{{if .Export}}{{.ImportPath}} {{.Export}}{{end}}' std \
    | while read -r pkg file; do \
        dst="/opt/go/pkg/$(echo "$pkg" | tr / _).a"; \
        cp "$file" "$dst"; \
        echo "packagefile $pkg=$dst"; \
    done > /opt/go/importcfg; \
    grep -q '^packagefile fmt=' /opt/go/importcfg; \
    rm -rf /go.tgz /usr/local/go /tmp/gocache

FROM ubuntu:24.04
ENV LANG=C.UTF-8
COPY deadsnakes.asc /etc/apt/keyrings/deadsnakes.asc
# Python 3.13 from the deadsnakes PPA; apt checks it by the key above, so plain http
RUN printf '%s\n' 'Types: deb' \
        'URIs: http://ppa.launchpadcontent.net/deadsnakes/ppa/ubuntu' \
        'Suites: noble' 'Components: main' \
        'Signed-By: /etc/apt/keyrings/deadsnakes.asc' \
        > /etc/apt/sources.list.d/deadsnakes.sources \
    && apt-get update && apt-get install -y --no-install-recommends \
        acl apache2 libapache2-mod-php php-cli php-mbstring php-intl procps sudo \
        gcc-14 g++-14 libc6-dev \
        python3 python3.13 \
        openjdk-21-jdk-headless \
    && ln -s gcc-14 /usr/bin/gcc && ln -s gcc-14 /usr/bin/cc && ln -s g++-14 /usr/bin/g++ \
    && rm -rf /usr/lib/jvm/*/jmods \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

COPY --from=fetch /opt/go /opt/go
COPY --from=fetch /jobe /var/www/html/jobe
COPY GoTask.php Python313Task.php /var/www/html/jobe/app/Libraries/

# Runs at once: one per Jobe user, the rest wait up to 10 s. 8, not Jobe's 16: on a weak
# server 16 runs share 2-4 cores, a run's wall time passes twice its CPU limit and Jobe
# kills it as tle; and 16 runs of 160 MB filled the 2 GB of the container (compose.yaml).
ARG JOBE_USERS=8
# As in jobeinabox: logs to the container output, no server version in replies.
# install needs the web server running to find its user; it makes the users jobe00..
# (uids up to 500, below the host's own) and builds runguard (root, mode 700: www-data
# runs it only through sudo).
RUN sed -i "s/public int \$jobe_max_users = 16;/public int \$jobe_max_users = ${JOBE_USERS};/" \
        /var/www/html/jobe/app/Config/Jobe.php \
    && grep -q "jobe_max_users = ${JOBE_USERS};" /var/www/html/jobe/app/Config/Jobe.php \
    && ln -sf /proc/self/fd/1 /var/log/apache2/access.log \
    && ln -sf /proc/self/fd/2 /var/log/apache2/error.log \
    && sed -i '1 i ServerName localhost' /etc/apache2/apache2.conf \
    && sed -i 's/^ServerTokens OS/ServerTokens Prod/; s/^ServerSignature On/ServerSignature Off/' \
        /etc/apache2/conf-enabled/security.conf \
    && mkdir -p /var/crash && chmod 777 /var/crash \
    && apache2ctl start \
    && cd /var/www/html/jobe && python3 install --max_uid=500 \
    && apache2ctl stop

EXPOSE 80
HEALTHCHECK --interval=1m --timeout=5s CMD python3 -c "import urllib.request as u; \
u.urlopen('http://localhost/jobe/index.php/restapi/languages', timeout=4)"
CMD ["/usr/sbin/apache2ctl", "-D", "FOREGROUND"]
