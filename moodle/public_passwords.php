<?php
// Public server: every demo account (admin, teacher1, studentNN, asdNN) gets a random password,
// the password policy goes back on. Prints "login password" lines: redirect them to a 600 file,
// e.g. docker compose exec -T moodle php < moodle/public_passwords.php > demo-accounts.txt
define("CLI_SCRIPT", true);
require "/var/www/html/config.php";
$users = $DB->get_records_select(
    "user",
    "deleted = 0 AND (username IN (?, ?) OR username LIKE ? OR username LIKE ?)",
    ["admin", "teacher1", "student%", "asd%"],
    "username"
);
foreach ($users as $u) {
    // 4 random bytes as hex + a fixed tail: meets the default policy (digit, upper, lower, symbol)
    $password = bin2hex(random_bytes(4)) . "Kx-7";
    update_internal_user_password($u, $password);
    echo "$u->username $password\n";
}
set_config("passwordpolicy", 1);
