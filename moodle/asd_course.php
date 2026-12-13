<?php
// Demo stand only: course «Алгоритмы и структуры данных (часть 3/3)» (ASD-3) laid out like the
// university LMS course: rating rules, materials, control works, three graph topics with
// practices of our LTI tool, grade categories, groups УИБО-01..03-25, students asd01..asd12
// and teacher1. New accounts get a random password, existing ones keep theirs (public_passwords.php
// sets and prints them). Idempotent: objects are found by
// shortname / username / name and reused; section names and texts are rewritten each run.
// Run inside the Moodle container (moodle/asd_seed.sh does it):
//   docker compose exec -T moodle php < moodle/asd_course.php
// The last line is ASD_JSON={...}: course id, LTI instances and lineitems, user ids (no secrets).

define('CLI_SCRIPT', true);
require '/var/www/html/config.php';
require_once($CFG->dirroot . '/course/lib.php');
require_once($CFG->dirroot . '/course/modlib.php');
require_once($CFG->dirroot . '/user/lib.php');
require_once($CFG->dirroot . '/group/lib.php');
require_once($CFG->dirroot . '/mod/lti/locallib.php');
require_once($CFG->libdir . '/gradelib.php');
require_once($CFG->libdir . '/resourcelib.php');

const SHORTNAME = 'ASD-3';
const TOOL_LAUNCH = '/lti/launch';

\core\session\manager::set_user(get_admin());

$students = [
    'asd01' => ['Вероника', 'Афанасьева', 'УИБО-01-25'],
    'asd02' => ['Глеб', 'Борисов', 'УИБО-01-25'],
    'asd03' => ['Таисия', 'Гаврилова', 'УИБО-01-25'],
    'asd04' => ['Матвей', 'Денисов', 'УИБО-01-25'],
    'asd05' => ['Злата', 'Ефимова', 'УИБО-02-25'],
    'asd06' => ['Тимофей', 'Жуков', 'УИБО-02-25'],
    'asd07' => ['Ульяна', 'Калинина', 'УИБО-02-25'],
    'asd08' => ['Савелий', 'Логинов', 'УИБО-02-25'],
    'asd09' => ['Арина', 'Мельникова', 'УИБО-03-25'],
    'asd10' => ['Фёдор', 'Назаров', 'УИБО-03-25'],
    'asd11' => ['Ева', 'Осипова', 'УИБО-03-25'],
    'asd12' => ['Лев', 'Пахомов', 'УИБО-03-25'],
];

// --- texts ------------------------------------------------------------------

$brs = <<<'HTML'
<p>Итог семестра складывается из баллов за работу в течение семестра и за зачёт.</p>
<table class="generaltable">
<thead><tr><th>Компонент</th><th>Что входит</th><th>Баллы</th></tr></thead>
<tbody>
<tr><td>БТК — текущий контроль</td><td>Контрольные работы №1–3 (10 / 10 / 13), тест по теории (7)</td><td>до 40</td></tr>
<tr><td>БП — посещаемость</td><td>Лекции и практические занятия</td><td>до 20</td></tr>
<tr><td>БСК — семестровый контроль</td><td>Итоговый тест и устная часть зачёта</td><td>до 40</td></tr>
<tr><td>БД — достижения</td><td>Задачи со звёздочкой, олимпиады, доклады</td><td>до 10</td></tr>
<tr><td>БПА — промежуточная аттестация</td><td>Перевод суммы в оценку: 85+ «отлично», 70–84 «хорошо», 55–69 «удовлетворительно»</td><td>—</td></tr>
</tbody>
</table>
<p>Практики в темах проверяются автоматически сразу после отправки решения, итог по практике
преподаватель публикует в журнал после дедлайна группы.</p>
HTML;

$about = <<<'HTML'
<p>Третья часть курса посвящена графам: как их хранить в памяти, как обходить и какие
классические задачи на них решаются за полиномиальное время.</p>
<ul>
<li>представление графа: матрица смежности, списки смежности, список рёбер;</li>
<li>обходы в ширину и в глубину, компоненты связности, поиск циклов, топологическая сортировка;</li>
<li>кратчайшие пути: BFS, алгоритм Дейкстры, Беллман — Форд, Флойд — Уоршелл;</li>
<li>минимальные остовные деревья: алгоритмы Прима и Крускала, система непересекающихся множеств.</li>
</ul>
<p>Решения задач принимаются на Python и C++. Ограничения по времени и памяти указаны в каждой задаче.</p>
HTML;

$materials = <<<'HTML'
<p>Слайды лекций выкладываются в день лекции, конспекты — в разделах тем ниже.</p>
<ul>
<li>Лекции 1–6 — графы, обходы, кратчайшие пути, остовы.</li>
<li>Практические занятия 1–6 — разбор задач практик и контрольных работ.</li>
</ul>
HTML;

$current = <<<'HTML'
<p>Контрольные работы пишутся на занятии, решения проверяются автоматически. КР №2 и №3 и тест по
теории откроются по ходу семестра.</p>
HTML;

$selfwork = <<<'HTML'
<p>Самостоятельная работа — практики с автопроверкой в разделах тем. Каждая практика открыта до
дедлайна группы, засчитывается последняя отправка до дедлайна.</p>
<ul>
<li>СР-1 — практика «Обходы графа (BFS/DFS)»;</li>
<li>СР-2 — практика «Алгоритм Дейкстры»;</li>
<li>СР-3 — практика «Прим и Крускал»;</li>
<li>СР-4 — задачи со звёздочкой из любой практики.</li>
</ul>
HTML;

$exam = <<<'HTML'
<p>Зачёт: итоговый тест по теории и устный разбор одной задачи из практик. К зачёту допускаются
студенты, набравшие не меньше 30 баллов за семестр.</p>
HTML;

$sections = [
    0 => ['', '<p>Преподаватель: Андреев Пётр. Вопросы по курсу — в форуме «Объявления» или на консультации.</p>'],
    1 => ['Балльно-рейтинговая система', $brs],
    2 => ['О чём курс', $about],
    3 => ['Материалы', $materials],
    4 => ['Задания текущего контроля', $current],
    5 => ['Задания для самостоятельной работы', $selfwork],
    6 => ['Зачёт (экзамен)', $exam],
    7 => ['Графы: представление и обходы', '<p>Матрица и списки смежности, BFS, DFS, компоненты связности, поиск цикла.</p>'],
    8 => ['Кратчайшие пути', '<p>Кратчайшие пути в невзвешенных и взвешенных графах, алгоритм Дейкстры с кучей.</p>'],
    9 => ['Остовные деревья', '<p>Минимальный остов: алгоритмы Прима и Крускала, система непересекающихся множеств.</p>'],
];

$pages = [
    // section => [name, html]
    [3, '📚 Литература', '<ol><li>Кормен Т. и др. Алгоритмы: построение и анализ. Гл. 22–24.</li>'
        . '<li>Седжвик Р. Алгоритмы на графах.</li><li>Шень А. Программирование: теоремы и задачи. Гл. 9.</li></ol>'],
    [6, '❓ Вопросы к зачёту', '<ol><li>Способы хранения графа и их сложность по памяти.</li>'
        . '<li>Обход в ширину: корректность и оценка времени.</li><li>Обход в глубину, времена входа и выхода.</li>'
        . '<li>Топологическая сортировка и поиск цикла.</li><li>Алгоритм Дейкстры: почему нельзя отрицательные веса.</li>'
        . '<li>Алгоритм Беллмана — Форда, отрицательные циклы.</li><li>Лемма о разрезе. Алгоритмы Прима и Крускала.</li>'
        . '<li>Система непересекающихся множеств: эвристики и оценка.</li></ol>'],
    [7, '📄 Конспект лекции. Обходы графа', '<h3>Обход в ширину</h3><p>Очередь вершин; каждая вершина '
        . 'попадает в очередь один раз, поэтому время — <code>O(n + m)</code>. Расстояние до вершины равно '
        . 'числу рёбер в кратчайшем пути.</p><h3>Обход в глубину</h3><p>Рекурсия или явный стек. Цвета '
        . 'вершин (белый, серый, чёрный) позволяют найти цикл в ориентированном графе.</p>'],
    [8, '📄 Конспект лекции. Алгоритм Дейкстры', '<p>Работает при неотрицательных весах. Из кучи '
        . 'достаём вершину с наименьшей оценкой расстояния, она окончательна; релаксируем её рёбра. '
        . 'С двоичной кучей — <code>O((n + m) log n)</code>.</p>'],
    [9, '📄 Конспект лекции. Остовные деревья', '<p><b>Крускал:</b> рёбра по возрастанию веса, '
        . 'берём ребро, если оно соединяет разные компоненты (DSU). <b>Прим:</b> растим дерево от одной '
        . 'вершины, каждый раз добавляя самое лёгкое ребро разреза.</p>'],
];

// key => [section, name, grade category, max grade]
$practices = [
    'kr1' => [4, 'Контрольная работа №1', 'Текущий контроль', 10],
    'bfs' => [7, '🧩 Практика. Обходы графа (BFS/DFS)', 'Самостоятельная работа', 10],
    'dijkstra' => [8, '🧩 Практика. Алгоритм Дейкстры', 'Самостоятельная работа', 10],
    'mst' => [9, '🧩 Практика. Прим и Крускал', 'Самостоятельная работа', 10],
];

// --- helpers ----------------------------------------------------------------

function ensure_user(string $username, string $first, string $last): int {
    global $DB, $CFG;
    $id = $DB->get_field('user', 'id', ['username' => $username, 'mnethostid' => $CFG->mnet_localhost_id]);
    if ($id) {
        return (int) $id;
    }
    return (int) user_create_user((object) [
        'username' => $username,
        // unknown to anyone until public_passwords.php sets the final one; the tail is for the policy
        'password' => bin2hex(random_bytes(8)) . 'Kx-7',
        'firstname' => $first,
        'lastname' => $last,
        'email' => "$username@example.com",
        'auth' => 'manual',
        'confirmed' => 1,
        'lang' => 'ru',
        'mnethostid' => $CFG->mnet_localhost_id,
    ]);
}

function find_cm(int $courseid, string $modname, string $name): ?stdClass {
    global $DB;
    $cm = $DB->get_record_sql(
        "SELECT cm.id, cm.instance FROM {course_modules} cm
           JOIN {modules} m ON m.id = cm.module
           JOIN {" . $modname . "} i ON i.id = cm.instance
          WHERE cm.course = ? AND m.name = ? AND i.name = ? AND cm.deletioninprogress = 0",
        [$courseid, $modname, $name],
        IGNORE_MULTIPLE
    );
    return $cm ?: null;
}

function ensure_category(int $courseid, string $name): int {
    $cat = grade_category::fetch(['courseid' => $courseid, 'fullname' => $name]);
    if (!$cat) {
        $cat = new grade_category(['courseid' => $courseid, 'fullname' => $name], false);
        $cat->insert();
    }
    return (int) $cat->id;
}

// --- course and sections ----------------------------------------------------

$course = $DB->get_record('course', ['shortname' => SHORTNAME]);
if (!$course) {
    $course = create_course((object) [
        'fullname' => 'Алгоритмы и структуры данных (часть 3/3)',
        'shortname' => SHORTNAME,
        'category' => 1,
        'format' => 'topics',
        'numsections' => count($sections) - 1,
        'summary' => '<p>Графы: представление, обходы, кратчайшие пути, остовные деревья.</p>',
        'summaryformat' => FORMAT_HTML,
        'lang' => 'ru',
        'showgrades' => 1,
    ]);
}
course_create_sections_if_missing($course, array_keys($sections));
foreach ($sections as $num => [$name, $summary]) {
    $section = $DB->get_record('course_sections', ['course' => $course->id, 'section' => $num], '*', MUST_EXIST);
    course_update_section($course, $section, [
        'name' => $name === '' ? null : $name,
        'summary' => $summary,
        'summaryformat' => FORMAT_HTML,
    ]);
}

// --- grade categories and the exam column -------------------------------------

$cats = [];
foreach (['Текущий контроль', 'Самостоятельная работа', 'Семестровый контроль'] as $name) {
    $cats[$name] = ensure_category($course->id, $name);
}
$examitem = ['courseid' => $course->id, 'itemtype' => 'manual', 'itemname' => 'Зачёт'];
if (!grade_item::fetch($examitem)) {
    (new grade_item($examitem + ['categoryid' => $cats['Семестровый контроль'], 'grademax' => 40], false))->insert();
}

// --- modules ------------------------------------------------------------------

$tool = $DB->get_record_select(
    'lti_types',
    'course = ? AND ' . $DB->sql_like('baseurl', '?'),
    [SITEID, '%' . TOOL_LAUNCH],
    '*',
    IGNORE_MULTIPLE
);
if (!$tool) {
    fwrite(STDERR, "LTI tool is not registered: run moodle/register_lti.php first\n");
    exit(1);
}

foreach ($pages as [$num, $name, $html]) {
    if (find_cm($course->id, 'page', $name)) {
        continue;
    }
    create_module((object) [
        'modulename' => 'page',
        'course' => $course->id,
        'section' => $num,
        'visible' => 1,
        'name' => $name,
        'introeditor' => ['text' => '', 'format' => FORMAT_HTML, 'itemid' => 0],
        'content' => $html,
        'contentformat' => FORMAT_HTML,
        'display' => RESOURCELIB_DISPLAY_OPEN,
        'printintro' => 0,
        'printlastmodified' => 1,
        'revision' => 1,
    ]);
}

$out = ['course_id' => (int) $course->id, 'course_title' => $course->fullname, 'practices' => [], 'users' => []];
foreach ($practices as $key => [$num, $name, $catname, $grade]) {
    $cm = find_cm($course->id, 'lti', $name);
    if (!$cm) {
        $info = create_module((object) [
            'modulename' => 'lti',
            'course' => $course->id,
            'section' => $num,
            'visible' => 1,
            'name' => $name,
            'introeditor' => ['text' => '', 'format' => FORMAT_HTML, 'itemid' => 0],
            'typeid' => $tool->id,
            'toolurl' => '',
            'securetoolurl' => '',
            'launchcontainer' => LTI_LAUNCH_CONTAINER_EMBED_NO_BLOCKS,
            'instructorchoicesendname' => LTI_SETTING_ALWAYS,
            'instructorchoicesendemailaddr' => LTI_SETTING_NEVER,
            'instructorchoiceacceptgrades' => LTI_SETTING_ALWAYS,
            'instructorcustomparameters' => '',
            'grade' => $grade,
            'gradecat' => $cats[$catname],
            'cmidnumber' => '',
            'showtitlelaunch' => 1,
            'showdescriptionlaunch' => 0,
            'icon' => '',
            'secureicon' => '',
        ]);
        $cm = (object) ['id' => $info->coursemodule, 'instance' => $info->instance];
    }
    $item = grade_item::fetch(['courseid' => $course->id, 'itemtype' => 'mod', 'itemmodule' => 'lti',
        'iteminstance' => $cm->instance, 'itemnumber' => 0]);
    // the lineitem URL Moodle itself sends in the launch (AGS endpoint claim)
    $lineitem = $item ? "{$CFG->wwwroot}/mod/lti/services.php/{$course->id}/lineitems/{$item->id}/lineitem?type_id={$tool->id}" : null;
    $out['practices'][$key] = ['name' => $name, 'cmid' => (int) $cm->id, 'instance' => (int) $cm->instance, 'lineitem' => $lineitem];
}

// --- people -------------------------------------------------------------------

$teacherid = ensure_user('teacher1', 'Пётр', 'Андреев');
$manual = enrol_get_plugin('manual');
$enrol = $DB->get_record('enrol', ['courseid' => $course->id, 'enrol' => 'manual'], '*', MUST_EXIST);
$context = context_course::instance($course->id);
$roles = [
    'student' => (int) $DB->get_field('role', 'id', ['shortname' => 'student'], MUST_EXIST),
    'editingteacher' => (int) $DB->get_field('role', 'id', ['shortname' => 'editingteacher'], MUST_EXIST),
];
if (!is_enrolled($context, $teacherid)) {
    $manual->enrol_user($enrol, $teacherid, $roles['editingteacher']);
}
foreach ($students as $username => [$first, $last, $groupname]) {
    $uid = ensure_user($username, $first, $last);
    if (!is_enrolled($context, $uid)) {
        $manual->enrol_user($enrol, $uid, $roles['student']);
    }
    $gid = groups_get_group_by_name($course->id, $groupname)
        ?: groups_create_group((object) ['courseid' => $course->id, 'name' => $groupname]);
    groups_add_member($gid, $uid); // a no-op for a member
    $out['users'][$username] = $uid;
}

echo 'ASD_JSON=' . json_encode($out, JSON_UNESCAPED_UNICODE) . PHP_EOL;
