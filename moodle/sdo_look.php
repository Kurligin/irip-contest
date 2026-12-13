<?php
// Demo stand only: make our Moodle copy look like the university LMS (Russian UI, Moscow time,
// site name, blue navbar, Inter font). Idempotent. Run:
//   docker compose cp moodle/mirea-gerb.png moodle:/tmp/mirea-gerb.png
//   docker compose cp moodle/lang-ru-5.3.zip moodle:/tmp/lang-ru.zip
//   docker compose exec -T moodle php < moodle/sdo_look.php
define('CLI_SCRIPT', true);
require '/var/www/html/config.php';
require_once($CFG->libdir . '/clilib.php');

$installed = get_string_manager()->get_list_of_translations(true);
if (!isset($installed['ru'])) {
    // From the repository when it is there: download.moodle.org stalls after 16 KB in some networks.
    $zip = new ZipArchive();
    try {
        if (is_readable('/tmp/lang-ru.zip') && $zip->open('/tmp/lang-ru.zip') === true) {
            $zip->extractTo(make_upload_directory('lang'));
            $zip->close();
        } else {
            $c = new tool_langimport\controller();
            $c->install_languagepacks('ru');
        }
    } catch (Throwable $e) {
        cli_writeln('langpack download failed: ' . $e->getMessage());
    }
    get_string_manager()->reset_caches();
    $installed = get_string_manager()->get_list_of_translations(true);
}
if (isset($installed['ru'])) {
    // Russian only, as in the university LMS: no language menu, every account in Russian
    set_config('lang', 'ru');
    set_config('langlist', 'ru');
    set_config('langmenu', 0);
    $DB->set_field_select('user', 'lang', 'ru', "lang <> 'ru'");
}
// "Фамилия Имя" everywhere, surname first
set_config('fullnamedisplay', 'lastname firstname');
set_config('timezone', 'Europe/Moscow');
set_config('forcetimezone', 'Europe/Moscow');

// SITE_NAME on a public server: without the university's name; leave the crest out too
$name = getenv('SITE_NAME') ?: 'Дистанционное обучение РТУ МИРЭА';
$site = get_site();
$site->fullname = $name;
$site->shortname = $name; // Boost shows shortname in the navbar
$DB->update_record('course', $site);

// Theme Boost: brand colour and SDO-like navbar (see design/sdo-tokens.md).
set_config('brandcolor', '#355ca7', 'theme_boost');
set_config('scss', str_replace('__SITE_NAME__', $name, <<<'SCSS'
body { font-family: "Inter", -apple-system, "Segoe UI", Roboto, Arial, sans-serif; font-size: 15px; }
.navbar.fixed-top { background-color: #355ca7 !important; border-bottom: 0; height: 61px; }
.navbar.fixed-top .navbar-brand, .navbar.fixed-top .nav-link, .navbar.fixed-top .primary-navigation .nav-link,
.navbar.fixed-top .usermenu .login, .navbar.fixed-top .popover-region-toggle .icon,
.navbar.fixed-top .editmode-switch-form label { color: #fff !important; }
.navbar.fixed-top .primary-navigation .nav-link.active { border-bottom-color: #fff !important; }
// Moodle 5.x draws the primary menu as design-system pills (.mds-nav-pill), not .nav-link
.navbar.fixed-top .mds-nav-pill { color: #fff !important; }
.navbar.fixed-top .mds-nav-pill:hover, .navbar.fixed-top .mds-nav-pill.active,
.navbar.fixed-top .mds-nav-pill[aria-current="true"] { background-color: rgba(255, 255, 255, .16) !important; }
.navbar.fixed-top .navbar-brand { font-weight: 700; font-size: 20px; display: flex; align-items: center; gap: 8px; }
.navbar.fixed-top .navbar-brand .logo { max-height: 45px; }
// Boost shows either the logo or the site name; the university LMS shows both.
.navbar.fixed-top .navbar-brand:has(img.logo)::after { content: "__SITE_NAME__"; color: #fff; white-space: nowrap; }
.btn-primary { background-color: #355ca7; border-color: #355ca7; }
.card, .btn, .form-control, .custom-select { border-radius: 8px; }
// LTI tools open inside the page: no default iframe border around them.
#contentframe { border: 0; display: block; }
SCSS), 'theme_boost');
// Navbar crest (compact logo). The PNG is piped into the container next to this script.
$crest = '/tmp/mirea-gerb.png';
if (is_readable($crest)) {
    $fs = get_file_storage();
    $ctx = context_system::instance();
    $fs->delete_area_files($ctx->id, 'core_admin', 'logocompact');
    $fs->create_file_from_pathname(['contextid' => $ctx->id, 'component' => 'core_admin',
        'filearea' => 'logocompact', 'itemid' => 0, 'filepath' => '/', 'filename' => 'mirea-gerb.png'], $crest);
    set_config('logocompact', '/mirea-gerb.png', 'core_admin');
}

// Course news forum created in English before the Russian pack was installed.
$DB->set_field('forum', 'name', 'Объявления', ['type' => 'news', 'name' => 'Announcements']);

set_config('additionalhtmlhead', '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&display=swap">');
// The tool inside the page tells its content height (frontend/src/Layout.tsx): the frame
// grows to it, so the page has one scroll, not a second one inside the frame. A dialog of the
// tool opens at the frame's top, which may be off screen: the page scrolls it under the
// navbar and tells the tool the height left above the bottom of the window and Moodle 5's
// sticky footer («Назад / Далее»). Only messages from that frame count; numbers are clamped.
set_config('additionalhtmlfooter', <<<'HTML'
<script>
window.addEventListener('message', function (e) {
  var frame = document.getElementById('contentframe');
  if (!frame || e.source !== frame.contentWindow || !e.data) return;
  if (e.data.type === 'irip:height') {
    var h = Math.min(Math.max(Number(e.data.height) || 0, 300), 20000);
    frame.style.setProperty('height', h + 'px', 'important');
  } else if (e.data.type === 'irip:show') {
    var nav = document.querySelector('.navbar.fixed-top');
    var foot = document.getElementById('sticky-footer');
    var navH = nav ? nav.offsetHeight : 0;
    var footH = foot && foot.offsetParent !== null ? foot.offsetHeight : 0;
    var top = Math.min(Math.max(Number(e.data.top) || 0, 0), 20000);
    var y = frame.getBoundingClientRect().top + window.scrollY + top - navH - 8;
    window.scrollTo({ top: Math.max(y, 0), behavior: 'instant' });
    var left = window.innerHeight - footH - 8 - (frame.getBoundingClientRect().top + top);
    e.source.postMessage({ type: 'irip:viewport', height: Math.max(Math.round(left), 240) }, e.origin);
  }
});
</script>
HTML);
theme_reset_all_caches();
purge_all_caches();
cli_writeln('ok: lang=' . $CFG->lang . ' site=' . $site->fullname);
