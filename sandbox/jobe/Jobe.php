<?php

/* Jobe's app/Config/Jobe.php of the pinned commit (Dockerfile, JOBE_COMMIT) with our
 * settings; the comments of the original are cut. The installer reads jobe_max_users
 * and clean_up_path from this file by regex: keep them literals on one line.
 */

namespace Config;

use CodeIgniter\Config\BaseConfig;

class Jobe extends BaseConfig
{
    // Runs need the key in the X-API-KEY header: a student program must not run
    // itself through Jobe's API. The key is made by entrypoint.sh, see __construct.
    public bool $require_api_keys = true;
    public array $api_keys = [];

    // One run per user jobe00..; the Dockerfile sets it from JOBE_USERS
    public int $jobe_max_users = 4;

    // The rest wait for a free user that long, then fail with outcome 21; the app's
    // HTTP timeout counts it (backend/app/sandbox/jobe.py, JOBE_WAIT_S)
    public int $jobe_wait_timeout = 60;
    public int $cputime_upper_limit_secs = 120;

    // Writable by all: files of a run's user are deleted here after the run.
    // /dev/shm, /dev/mqueue (POSIX queues) and /var/lib/php/sessions are added to
    // Jobe's list; System V IPC objects go by jobe-ipc-clean (Dockerfile).
    public string $clean_up_path = '/tmp;/var/tmp;/var/crash;/run/lock;/var/lock;/dev/shm;/dev/mqueue;/var/lib/php/sessions';
    public bool $debugging = false;

    public string $python3_version = 'python3';

    public bool $cpu_pinning_enabled = false;
    public int $cpu_pinning_num_cores = 8;

    // javac sees one core and gets a bounded heap: 4 compilations at once must fit
    // the container's memory (compose.yaml, mem_limit). Run flags of java come with
    // each request (jobe.py, JAVA_ARGS), they replace java_extraflags.
    public string $javac_extraflags = '-J-XX:ActiveProcessorCount=1 -J-Xmx256m';
    public string $java_extraflags = '-XX:ActiveProcessorCount=1';

    public function __construct()
    {
        parent::__construct();
        // Read last, so no environment variable overrides it. No key file or a short
        // one: no key is accepted and every run is refused.
        $key = trim((string) @file_get_contents('/etc/jobe/key/api_key'));
        $this->api_keys = strlen($key) >= 32 ? [$key => 0] : [];
    }
}
