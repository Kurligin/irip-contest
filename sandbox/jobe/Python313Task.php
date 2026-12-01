<?php

/* Python 3.13 from the deadsnakes PPA, next to the system Python 3.12 (python3).
 * Jobe's language id is the file name in lower case: "python313".
 * The same as Jobe's Python3Task, only with its own interpreter.
 */

namespace Jobe;

class Python313Task extends LanguageTask
{
    const PYTHON = '/usr/bin/python3.13';

    public function __construct($filename, $input, $params)
    {
        parent::__construct($filename, $input, $params);
        $this->default_params['interpreterargs'] = array('-BE');
    }

    public static function getVersionCommand()
    {
        return array(self::PYTHON . ' --version', '/Python ([0-9._]*)/');
    }

    public function compile()
    {
        $cmd = self::PYTHON . " -m py_compile {$this->sourceFileName}";
        $this->executableFileName = $this->sourceFileName;
        list($output, $this->cmpinfo) = $this->runInSandbox($cmd);
        if (!empty($this->cmpinfo) && !empty($output)) {
            $this->cmpinfo = $output . '\n' . $this->cmpinfo;
        }
    }

    public function defaultFileName($sourcecode)
    {
        return 'prog.py';
    }

    public function getExecutablePath()
    {
        return self::PYTHON;
    }

    public function getTargetFile()
    {
        return $this->sourceFileName;
    }
}
