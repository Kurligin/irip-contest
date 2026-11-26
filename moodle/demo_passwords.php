<?php
// Demo stand only: every demo account (admin, teacher1, studentNN) gets password = login.
define("CLI_SCRIPT", true);
require "/var/www/html/config.php";
set_config("passwordpolicy", 0);
$n = 0;
foreach ($DB->get_records_select("user", "username IN (?, ?) OR username LIKE ?", ["admin", "teacher1", "student%"]) as $u) {
    update_internal_user_password($u, $u->username);
    $n++;
}
echo "passwords reset: $n\n";
