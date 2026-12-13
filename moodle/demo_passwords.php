<?php
// Closed stand only, by hand: every demo account (admin, teacher1, studentNN, asdNN) gets
// password = login. Never on a machine others can reach; start.sh does not run it.
define("CLI_SCRIPT", true);
require "/var/www/html/config.php";
set_config("passwordpolicy", 0);
$n = 0;
foreach ($DB->get_records_select("user", "username IN (?, ?) OR username LIKE ? OR username LIKE ?", ["admin", "teacher1", "student%", "asd%"]) as $u) {
    update_internal_user_password($u, $u->username);
    $n++;
}
echo "passwords reset: $n\n";
