<?php
// Registers the contest service as a site-level LTI 1.3 external tool:
// new window, accepts grades, tool public key via our JWKS URL (or pasted as PEM when
// TOOL_PUBLIC_KEY is set: Moodle blocks fetching private-network URLs and non-80/443 ports
// by default, so a stand on 192.168.x.x:8000 needs the pasted key). Idempotent:
// a second run updates the tool with the same launch URL and keeps its client_id.
// Run inside the Moodle container (TOOL_URL = where Moodle and browsers reach the backend):
//   docker compose exec -T -e TOOL_URL=http://192.168.1.50:8000 moodle php < moodle/register_lti.php
// Prints LTI_* lines for the backend .env.
// Checked against Moodle 4.5 and 5.3 mod/lti/locallib.php: lti_add_type, lti_update_type,
// lti_prepare_type_for_save (on update a missing lti_clientid gets regenerated).

define('CLI_SCRIPT', true);
require('/var/www/html/config.php');
require_once($CFG->dirroot . '/mod/lti/locallib.php');

const TOOL_NAME = 'IRIP Contest';

$toolurl = rtrim((string) getenv('TOOL_URL'), '/');
if (!preg_match('#^https?://#', $toolurl)) {
    fwrite(STDERR, "TOOL_URL is not set, e.g. TOOL_URL=http://192.168.1.50:8000\n");
    exit(1);
}

$config = (object) [
    'lti_typename' => TOOL_NAME,
    'lti_toolurl' => $toolurl . '/lti/launch',
    'lti_description' => 'Programming contests with automatic judging',
    'lti_ltiversion' => LTI_VERSION_1P3,
    'lti_keytype' => LTI_JWK_KEYSET,
    'lti_publickeyset' => $toolurl . '/lti/jwks',
    'lti_initiatelogin' => $toolurl . '/lti/login',
    'lti_redirectionuris' => $toolurl . '/lti/launch',
    'lti_coursevisible' => LTI_COURSEVISIBLE_ACTIVITYCHOOSER,
    // inside the Moodle page, without side blocks; works while Moodle and the tool are
    // same-site (one host). On another domain an iframe needs third-party cookies
    // (Safari blocks them): then use LTI_LAUNCH_CONTAINER_WINDOW.
    'lti_launchcontainer' => LTI_LAUNCH_CONTAINER_EMBED_NO_BLOCKS,
    'lti_contentitem' => 0,
    'lti_customparameters' => '',
    'lti_forcessl' => 0,
    'lti_organizationid_default' => LTI_DEFAULT_ORGID_SITEID,
    'lti_sendname' => LTI_SETTING_ALWAYS,
    'lti_sendemailaddr' => LTI_SETTING_NEVER,
    'lti_acceptgrades' => LTI_SETTING_ALWAYS,
    // AGS: 1 = grade sync only (score, result and lineitem read scopes)
    'ltiservice_gradesynchronization' => 1,
];
$publickey = trim((string) getenv('TOOL_PUBLIC_KEY'));
if ($publickey !== '') {
    $config->lti_keytype = LTI_RSA_KEY;
    $config->lti_publickey = $publickey;
    unset($config->lti_publickeyset);
}

// Find our tool by its launch URL, not by name: an admin may rename it in the UI.
$found = $DB->get_records_select(
    'lti_types',
    'course = :course AND ' . $DB->sql_compare_text('baseurl') . ' = ' . $DB->sql_compare_text(':baseurl'),
    ['course' => SITEID, 'baseurl' => $config->lti_toolurl],
    'id ASC'
);
$existing = $found ? reset($found) : null;
if (count($found) > 1) {
    fwrite(STDERR, 'WARNING: ' . count($found) . " tools point to {$config->lti_toolurl}"
        . " (ids " . implode(', ', array_keys($found)) . "), updating the oldest id {$existing->id}\n");
}
if ($existing) {
    $type = (object) ['id' => $existing->id, 'state' => LTI_TOOL_STATE_CONFIGURED];
    $config->lti_clientid = $existing->clientid;
    lti_update_type($type, $config);
    $typeid = $existing->id;
} else {
    $type = (object) [
        'state' => LTI_TOOL_STATE_CONFIGURED,
        'course' => SITEID,
        'createdby' => get_admin()->id,
    ];
    $typeid = lti_add_type($type, $config);
}

$tool = $DB->get_record('lti_types', ['id' => $typeid], '*', MUST_EXIST);
$wwwroot = $CFG->wwwroot;
echo "LTI_ISSUER={$wwwroot}\n";
echo "LTI_CLIENT_ID={$tool->clientid}\n";
// Moodle sends the tool type id as deployment_id
echo "LTI_DEPLOYMENT_ID={$tool->id}\n";
echo "LTI_AUTH_URL={$wwwroot}/mod/lti/auth.php\n";
echo "LTI_TOKEN_URL={$wwwroot}/mod/lti/token.php\n";
echo "LTI_JWKS_URL={$wwwroot}/mod/lti/certs.php\n";
