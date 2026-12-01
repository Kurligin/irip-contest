<?php

/* Go: one file of package main. Jobe's language id is "go".
 *
 * Compiled with the bare compiler and linker against the standard library built
 * into the image (/opt/go/importcfg), not with `go build`: no build cache to write,
 * no shared cache a student could poison, and a run starts in a fraction of a second.
 * Pure Go only (no cgo), the standard library only.
 */

namespace Jobe;

class GoTask extends LanguageTask
{
    const COMPILE = '/opt/go/bin/compile';
    const LINK = '/opt/go/bin/link';
    const IMPORTCFG = '/opt/go/importcfg';
    // Jobe's memory limit is a limit of address space, and the Go runtime reserves
    // a lot of it at start (page summaries for the whole heap range) without using it:
    // a run gets this much on top of the memory limit, the compiler a fixed amount
    const RESERVED_MB = 800;
    const COMPILE_MB = 2000;

    public function __construct($filename, $input, $params)
    {
        parent::__construct($filename, $input, $params);
        // the Go runtime starts several threads, and they count against nproc
        $this->default_params['numprocs'] = 64;
    }

    protected function getParam($key, $iscompile = false)
    {
        $param = parent::getParam($key, $iscompile);
        if ($key == 'memorylimit' && $param != 0) {
            return $iscompile ? self::COMPILE_MB : $param + self::RESERVED_MB;
        }
        return $param;
    }

    public static function getVersionCommand()
    {
        return array(self::COMPILE . ' -V', '/go([0-9.]+)/');
    }

    public function compile()
    {
        $src = basename($this->sourceFileName);
        $this->executableFileName = $exe = "$src.exe";
        $cfg = self::IMPORTCFG;
        // the compiler prints errors to stdout, Jobe takes a compile error from stderr
        $cmd = self::COMPILE . " -p main -complete -dwarf=false -importcfg $cfg -o $src.a $src 1>&2"
            . " && " . self::LINK . " -s -w -importcfg $cfg -o $exe $src.a 1>&2";
        list($output, $this->cmpinfo) = $this->runInSandbox($cmd);
    }

    public function defaultFileName($sourcecode)
    {
        return 'prog.go';
    }

    public function getExecutablePath()
    {
        return "./" . $this->executableFileName;
    }

    public function getTargetFile()
    {
        return '';
    }
}
