<?php
// Enables REST web services and creates two external services with admin tokens.
// Idempotent, only adds: functions and file downloads. Run inside the Moodle container:
//   docker compose exec -T moodle php < moodle/setup_ws.php
// Prints MOODLE_WS_TOKEN=... and MOODLE_ADMIN_WS_TOKEN=... for the .env file.

define('CLI_SCRIPT', true);
require('/var/www/html/config.php');

$services = [
    'irip-groups' => [
        'env' => 'MOODLE_WS_TOKEN',
        'functions' => [
            'core_group_get_course_groups',
            'core_enrol_get_enrolled_users',
            // course materials for task generation: the tree, files, lessons
            'core_course_get_contents',
            'mod_lesson_get_pages',
            // the gradebook before publishing: which grades were typed by hand
            'gradereport_user_get_grade_items',
        ],
        'downloadfiles' => 1,
    ],
    'irip-admin' => [
        'env' => 'MOODLE_ADMIN_WS_TOKEN',
        'functions' => [
            'core_course_create_courses',
            'core_course_get_courses_by_field',
            'core_user_create_users',
            'core_user_get_users_by_field',
            'enrol_manual_enrol_users',
            'core_enrol_get_enrolled_users',
            'core_group_create_groups',
            'core_group_get_course_groups',
            'core_group_add_group_members',
        ],
    ],
];

set_config('enablewebservices', 1);
$protocols = array_filter(explode(',', (string) get_config('core', 'webserviceprotocols')));
if (!in_array('rest', $protocols)) {
    $protocols[] = 'rest';
    set_config('webserviceprotocols', implode(',', $protocols));
}

$admin = get_admin();
$context = context_system::instance();

foreach ($services as $shortname => $def) {
    $service = $DB->get_record('external_services', ['shortname' => $shortname]);
    if (!$service) {
        $service = (object) [
            'name' => $shortname,
            'shortname' => $shortname,
            'enabled' => 1,
            'restrictedusers' => 0,
            'downloadfiles' => $def['downloadfiles'] ?? 0,
            'uploadfiles' => 0,
            'timecreated' => time(),
        ];
        $service->id = $DB->insert_record('external_services', $service);
    }
    $downloads = $def['downloadfiles'] ?? 0;
    if ($downloads && !$service->downloadfiles) {
        $DB->set_field('external_services', 'downloadfiles', 1, ['id' => $service->id]);
    }
    foreach ($def['functions'] as $function) {
        $exists = $DB->record_exists(
            'external_services_functions',
            ['externalserviceid' => $service->id, 'functionname' => $function]
        );
        if (!$exists) {
            $DB->insert_record(
                'external_services_functions',
                (object) ['externalserviceid' => $service->id, 'functionname' => $function]
            );
        }
    }
    $token = $DB->get_field(
        'external_tokens',
        'token',
        ['externalserviceid' => $service->id, 'userid' => $admin->id, 'tokentype' => EXTERNAL_TOKEN_PERMANENT],
        IGNORE_MULTIPLE
    );
    if (!$token) {
        $token = \core_external\util::generate_token(
            EXTERNAL_TOKEN_PERMANENT,
            $service,
            $admin->id,
            $context,
            0,
            '',
            $shortname
        );
    }
    echo $def['env'] . '=' . $token . PHP_EOL;
}
