# Jobe (github.com/trampgeek/jobe, the sandbox of Moodle CodeRunner) with fixed language
# versions: C/C++ GCC 14 (-std=gnu++17/20/23 by the variant), Python 3.12 and 3.13,
# OpenJDK 21, Go 1.27. Follows trampgeek/jobeinabox, on Ubuntu 24.04 LTS instead of 26.04
# (its Python 3.12 is the one teachers asked for) and without Octave, Node.js and Pascal.
# Build: docker compose build jobe. No Rust: rustup's minimal toolchain alone is 525 MB
# (rustc 1.100.1, measured on 2026-12-01).
#
# Everything is pinned: the base image by digest, Jobe and Go by sha256, apt packages by
# the archive snapshot of APT_SNAPSHOT (snapshot.ubuntu.com, and Launchpad's snapshots
# for the deadsnakes PPA, which itself keeps only its latest build) plus exact versions
# of the compilers. A new version means a new snapshot date and new versions below.

ARG UBUNTU=ubuntu:24.04@sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b
ARG APT_SNAPSHOT=20261130T000000Z

FROM ${UBUNTU} AS fetch
ARG TARGETARCH
ARG APT_SNAPSHOT
ARG JOBE_COMMIT=2b6dc76b354015474a4ca128256ab9c853c3385a
ARG JOBE_SHA256=de2daa2975e549236689211d44f60850f913f8bc761c95f6455ea7275fae1cc8
ARG GO_VERSION=1.27.4
ARG GO_SHA256_amd64=7226736c2339719cda28fbf3a54d71aa63bcefe376e98cef00034268dab24840
ARG GO_SHA256_arm64=3392582988a273a87ab5043ee1b2c9c17a2c3c00580bf9326c47a2e0aaaeac92
RUN apt-get update --snapshot "$APT_SNAPSHOT" \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
# the commit of tag v2.2.2; a pinned commit, not the tag, which can move
RUN curl -fsSL -o /jobe.tgz \
        "https://github.com/trampgeek/jobe/archive/${JOBE_COMMIT}.tar.gz" \
    && echo "$JOBE_SHA256  /jobe.tgz" | sha256sum -c - \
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

FROM ${UBUNTU}
ARG APT_SNAPSHOT
ENV LANG=C.UTF-8
COPY deadsnakes.asc /etc/apt/keyrings/deadsnakes.asc
# Python 3.13 from the deadsnakes PPA, checked by the key above. Its snapshot server is
# https only, so ca-certificates go first, from the live archive over plain http. install
# takes --snapshot too: without it apt also sees the live archive, and a newer gcc-14 there
# breaks the pinned one.
RUN apt-get update --snapshot "$APT_SNAPSHOT" \
    && apt-get install -y --no-install-recommends ca-certificates \
    && printf '%s\n' 'Types: deb' \
        'URIs: http://ppa.launchpadcontent.net/deadsnakes/ppa/ubuntu' \
        'Suites: noble' 'Components: main' \
        'Signed-By: /etc/apt/keyrings/deadsnakes.asc' \
        > /etc/apt/sources.list.d/deadsnakes.sources \
    && apt-get update --snapshot "$APT_SNAPSHOT" \
    && apt-get install --snapshot "$APT_SNAPSHOT" -y --no-install-recommends \
        acl apache2 libapache2-mod-php php-cli php-mbstring php-intl procps sudo iptables \
        gcc-14=14.2.0-4ubuntu2~24.04.1 g++-14=14.2.0-4ubuntu2~24.04.1 libc6-dev \
        python3=3.12.3-0ubuntu2.1 python3.13=3.13.18-1+noble1 \
        openjdk-21-jdk-headless=21.0.13.1+2-1~24.04.1 \
    && ln -s gcc-14 /usr/bin/gcc && ln -s gcc-14 /usr/bin/cc && ln -s g++-14 /usr/bin/g++ \
    && rm -rf /usr/lib/jvm/*/jmods \
    && rm -rf /usr/share/doc/* /usr/share/man/* /usr/share/info/* /usr/lib/jvm/*/man \
    && a=$(gcc-14 -print-multiarch) \
    && rm -f /usr/lib/gcc/$a/14/lib*san* /usr/lib/$a/lib*san.so* \
    && apt-get clean && rm -rf /var/lib/apt/lists/*
# Above, in the same layer (a later one would not shrink the image): the sanitizers
# (-fsanitize, 40 MB) and the docs. A student compiles with the variant's -std only
# (jobe.py, compileargs), so nothing reaches them; they pay for the header below.

# Most students start with #include <bits/stdc++.h>. GCC 14 compiles that header in about
# 1.5 s, and Jobe compiles the work anew for every test: 8 tests are 12 s of the same
# compilation. Precompiled, it loads in about 0.3 s. GCC takes a .gch only when it was
# built with the flags of the compilation (jobe.py sends the variant's -std and nothing
# else, CppTask adds only -o), so this one is built with exactly -std=gnu++17: C++17 is
# the default variant ("cpp"). C++20 and C++23 compile the header as before, their .gch
# would be 153 and 167 MB more. A directory of .gch: GCC tries each file in it, so
# another -std can be added later. The build fails if GCC does not take it.
RUN set -e; \
    h=/usr/include/$(gcc -print-multiarch)/c++/14/bits/stdc++.h; \
    mkdir "$h.gch"; \
    g++ -std=gnu++17 -x c++-header "$h" -o "$h.gch/gnu++17.gch"; \
    printf '#include <bits/stdc++.h>\nint main() {}\n' > /tmp/pch.cpp; \
    g++ -std=gnu++17 -H -o /tmp/pch /tmp/pch.cpp 2>&1 | grep -q '^! .*/gnu++17\.gch$'; \
    rm -f /tmp/pch /tmp/pch.cpp

COPY --from=fetch /opt/go /opt/go
COPY --from=fetch /jobe /var/www/html/jobe
COPY GoTask.php Python313Task.php /var/www/html/jobe/app/Libraries/
COPY Jobe.php /var/www/html/jobe/app/Config/Jobe.php
COPY --chmod=755 entrypoint.sh /usr/local/bin/jobe-entrypoint
COPY --chmod=755 ipc-clean.sh /usr/local/sbin/jobe-ipc-clean

# Runs at once: one per Jobe user, the rest wait up to 60 s (Jobe.php). As many as the
# cores of the stand (4): more runs than cores stretch a run's wall time past its kill
# time and Jobe calls it tle. compose.yaml passes the same JOBE_USERS to the app.
ARG JOBE_USERS=4
# Processes and threads of one Java run or javac, Jobe's minimum is 256: the JVM on one
# core starts 13 threads, javac fits in 24 (measured on the stand, 2026-12-02). jobe.py
# sends the same (JAVA_NUMPROCS).
ARG JAVA_NUMPROCS=64
# Jobe's own limits, patched in its sources of the pinned commit:
# - a compilation gets at least 10 s of CPU, not 2: GCC 14 with <bits/stdc++.h> and
#   -std=gnu++23 takes 2-3 s alone, and over 2 s on a busy server was a false ce;
# - the wall clock kill comes at 3x CPU time + 1 s, not 2x: with every core busy a run
#   waits for its CPU and was killed as tle well before its CPU limit;
# - after a run, every process of its user is killed and its System V IPC objects are
#   removed (jobe-ipc-clean), before Jobe deletes its files: Jobe's one pkill misses a
#   program that keeps forking, and it would live on into the next run of that user;
# - a run (not a compilation) appends the exit code of its shell to stderr as a last
#   line "@exit=N", after a newline of its own (stderr may end mid-line): Jobe gives a
#   verdict by stderr alone, jobe.py takes it by the code;
#   runguard's own --outexit is not used, its file is opened by a path in the run's
#   directory, which the student owns (a symlink there would be written by root);
# - Java gets JAVA_NUMPROCS processes, not 256;
# - Jobe's semaphore over its users is 0600, not PHP's default 0666: a program that
#   took it (semop without SEM_UNDO) would stall every run after it.
# As in jobeinabox: logs to the container output, no server version in replies.
# install needs the web server running to find its user; it makes the users jobe00..
# (uids up to 500, below the host's own) and builds runguard (root, mode 700: www-data
# runs it only through sudo); its sudoers rule cleans every clean_up_path dir of Jobe.php.
# /etc/jobe holds the API key (entrypoint.sh): www-data reads it, students cannot.
RUN cd /var/www/html/jobe \
    && sed -i "s/public int \$jobe_max_users = 4;/public int \$jobe_max_users = ${JOBE_USERS};/" \
        app/Config/Jobe.php \
    && grep -q "jobe_max_users = ${JOBE_USERS};" app/Config/Jobe.php \
    && sed -i "s/^\( *'cputime' *=> *\)2,/\110,/; s/\$killtime = 2 \* \$cputime;/\$killtime = 3 * \$cputime + 1;/" \
        app/Libraries/LanguageTask.php \
    && grep -q "'cputime' *=> *10," app/Libraries/LanguageTask.php \
    && grep -q 'killtime = 3 \* \$cputime + 1;' app/Libraries/LanguageTask.php \
    && sed -i 's|^\( *\)\$this->removeTemporaryFiles(\$this->user);|\1exec("sudo /usr/local/sbin/jobe-ipc-clean {\$this->user}");\n&|' \
        app/Libraries/LanguageTask.php \
    && grep -A1 'jobe-ipc-clean {$this->user}' app/Libraries/LanguageTask.php \
        | grep -q 'removeTemporaryFiles($this->user);' \
    && sed -i "s/escapeshellarg(\$wrappedCmd)/escapeshellarg(\$iscompile ? \$wrappedCmd : \$wrappedCmd . '; e=\$?; echo >\&2; echo @exit=\$e >\&2; exit \$e')/" \
        app/Libraries/LanguageTask.php \
    && grep -q "wrappedCmd . '; e=\$?; echo >&2; echo @exit=\$e >&2; exit \$e')" app/Libraries/LanguageTask.php \
    && sed -i "/numprocs/s/ 256;/ ${JAVA_NUMPROCS};/; /numprocs/s/< 256/< ${JAVA_NUMPROCS}/" \
        app/Libraries/JavaTask.php \
    && ! grep -q 'numprocs.*256' app/Libraries/JavaTask.php \
    && test "$(grep -c "numprocs.*${JAVA_NUMPROCS}" app/Libraries/JavaTask.php)" = 3 \
    && grep -q 'exec("sudo /usr/local/sbin/jobe-ipc-clean {$this->user}");' \
        app/Libraries/LanguageTask.php \
    && sed -i 's/sem_get(\$key);/sem_get($key, 1, 0600);/' app/Libraries/LanguageTask.php \
    && test "$(grep -c 'sem_get(\$key, 1, 0600);' app/Libraries/LanguageTask.php)" = 2 \
    && ! grep -q 'sem_get(\$key);' app/Libraries/LanguageTask.php \
    && echo 'www-data ALL=(root) NOPASSWD: /usr/local/sbin/jobe-ipc-clean' \
        > /etc/sudoers.d/jobe-ipc && chmod 440 /etc/sudoers.d/jobe-ipc \
    && chown www-data:www-data app/Config/Jobe.php \
    && ln -sf /proc/self/fd/1 /var/log/apache2/access.log \
    && ln -sf /proc/self/fd/1 /var/log/apache2/other_vhosts_access.log \
    && ln -sf /proc/self/fd/2 /var/log/apache2/error.log \
    && sed -i '1 i ServerName localhost' /etc/apache2/apache2.conf \
    && sed -i 's/^ServerTokens OS/ServerTokens Prod/; s/^ServerSignature On/ServerSignature Off/' \
        /etc/apache2/conf-enabled/security.conf \
    && mkdir -p /var/crash && chmod 1777 /var/crash \
    && install -d -m 750 -o root -g www-data /etc/jobe /etc/jobe/key \
    && apache2ctl start \
    && python3 install --max_uid=500 \
    && apache2ctl stop

EXPOSE 80
# healthy = Apache answers and the API key is made (app and worker wait for it)
HEALTHCHECK --interval=1m --timeout=5s --start-period=1m --start-interval=2s \
    CMD test -s /etc/jobe/key/api_key && python3 -c "import urllib.request as u; \
u.urlopen('http://localhost/jobe/index.php/restapi/languages', timeout=4)"
ENTRYPOINT ["/usr/local/bin/jobe-entrypoint"]
